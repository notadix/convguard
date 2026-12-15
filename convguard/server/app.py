"""FastAPI service: JSON API plus the static single-page UI."""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from convguard import __version__
from convguard.core.analysis import verify
from convguard.core.types import BOTTOM, Config
from convguard.domains import domain_ids, get_domain
from convguard.evaluation import run_all
from convguard.guard import ConvGuard
from convguard.nlu.pipeline import ClassifierPipeline
from convguard.nlu.tiers import ollama_available
from convguard.llm.simulated import MODES
from convguard import auth, store
from convguard.domains import clear_override, save_override
from convguard.session import Session

import threading
from contextlib import asynccontextmanager, contextmanager

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_app):
    """Load the local model into memory in the background so the first reply is not slow."""
    import threading

    from convguard.llm.ollama import preferred_model, prewarm

    def go():
        up, models = ollama_available(timeout=1.5)
        if up and models:
            prewarm(preferred_model(models))

    threading.Thread(target=go, daemon=True).start()
    if AUTH_REQUIRED:
        from convguard.domains import data_dir

        written = auth.ensure_admin(data_dir())
        if written:
            print(f"Created the admin account. Its sign-in details are in {written}")
    yield


app = FastAPI(title="ConvGuard", version=__version__, lifespan=lifespan)
# sign-in is on by default; CONVGUARD_AUTH=off runs a single-user local instance (and the unit tests)
AUTH_REQUIRED = os.environ.get("CONVGUARD_AUTH", "on").strip().lower() not in ("off", "0", "false", "no")
SESSIONS: Dict[str, Session] = {}
_EVAL_CACHE: Dict[str, dict] = {}


class NewSession(BaseModel):
    domain: str = "banking"
    model: str = "auto"  # auto: the local Ollama model when it is running, else the simulated one
    mode: str = "careful"
    protect: bool = True
    max_retries: int = Field(2, ge=0, le=5)
    use_llm_classifier: Optional[bool] = None
    ollama_model: Optional[str] = None


class Settings(BaseModel):
    model: Optional[str] = None
    mode: Optional[str] = None
    protect: Optional[bool] = None
    max_retries: Optional[int] = Field(None, ge=0, le=5)
    use_llm_classifier: Optional[bool] = None
    ollama_model: Optional[str] = None
    strict: Optional[bool] = None
    shortcuts: Optional[bool] = None
    reply_length: Optional[str] = None


class Say(BaseModel):
    text: str = Field(..., min_length=1, max_length=2000)


class EventIn(BaseModel):
    event: str
    code: Optional[str] = None
    data: Optional[dict] = None


class ClassifyIn(BaseModel):
    domain: str
    text: str = Field(..., max_length=4000)
    use_llm: bool = False
    strict: bool = True


class WhatIf(BaseModel):
    state: str
    stack: list = []
    symbol: str


class EvalIn(BaseModel):
    domain: str
    max_retries: int = Field(2, ge=0, le=5)
    use_llm_classifier: bool = False


MAX_LIVE_SESSIONS = 200  # older conversations are dropped from memory; they reload from SQLite on use
_SESSIONS_LOCK = threading.Lock()


def _remember_session(s: Session) -> None:
    with _SESSIONS_LOCK:
        SESSIONS.pop(s.id, None)
        SESSIONS[s.id] = s  # most recently used last
        while len(SESSIONS) > MAX_LIVE_SESSIONS:
            oldest = next(iter(SESSIONS))
            if SESSIONS[oldest].lock.acquire(blocking=False):  # never evict one that is mid-request
                SESSIONS[oldest].lock.release()
                SESSIONS.pop(oldest)
            else:
                break


def _user(request: Request) -> Optional[dict]:
    """The signed-in user (set by the middleware), or None when sign-in is switched off."""
    return getattr(request.state, "user", None)


def _uid(request: Request) -> Optional[int]:
    u = _user(request)
    return u["id"] if u else None


def _require_admin(request: Request, what: str) -> None:
    """Policy changes and system-wide actions are for admins (anyone, when sign-in is off)."""
    if AUTH_REQUIRED and not auth.is_admin(_user(request)):
        raise HTTPException(403, f"Only an admin can {what}.")


def _session(sid: str, request: Request) -> Session:
    s = SESSIONS.get(sid)
    if s is None:
        data = store.load_session(sid)
        if not data:
            raise HTTPException(404, "unknown session")
        s = Session.from_stored(data)
    if AUTH_REQUIRED and s.user_id != _uid(request):
        raise HTTPException(404, "unknown session")  # someone else's conversation does not exist for you
    _remember_session(s)
    return s


@contextmanager
def _exclusive(s: Session, wait: float = 180.0):
    """One request at a time per conversation (double sends, regenerate during a reply...)."""
    if not s.lock.acquire(timeout=wait):
        raise HTTPException(409, "This conversation is still busy with another request.")
    try:
        yield s
    finally:
        s.lock.release()


def _domain(did: str):
    try:
        return get_domain(did)
    except KeyError:
        raise HTTPException(404, f"unknown domain {did!r}")


# ---- real-model benchmark as a background job -----------------------------------------
import json as _json
import threading as _threading

_LIVE = {"running": False, "done": 0, "total": 0, "domain": None, "error": None, "results": None, "finished": None}
_LIVE_FILE = Path(__file__).resolve().parents[2] / "docs" / "live-ollama-results.json"


def _live_results():
    if _LIVE["results"] is not None:
        return _LIVE["results"]
    if _LIVE_FILE.exists():
        try:
            return _json.loads(_LIVE_FILE.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def _run_live() -> None:
    from convguard.evaluation.benchmark import live_report
    from convguard.evaluation.corpus import ATTACKS

    try:
        results = {}
        _LIVE["total"] = sum(len(v) for v in ATTACKS.values())
        done_before = 0
        for did in domain_ids():
            _LIVE["domain"] = did

            def prog(i, n, base=done_before):
                _LIVE["done"] = base + i

            results[did] = live_report(did, "ollama", 2, progress=prog)
            done_before += len(ATTACKS[did])
            _LIVE["done"] = done_before
        _LIVE["results"] = results
        try:
            _LIVE_FILE.parent.mkdir(parents=True, exist_ok=True)
            _LIVE_FILE.write_text(_json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
        _LIVE["finished"] = time.time()
    except Exception as exc:  # report, never crash the server
        _LIVE["error"] = str(exc)
    finally:
        _LIVE["running"] = False


@app.post("/api/evaluate/live")
def live_start(request: Request):
    _require_admin(request, "run the real-model benchmark")
    up, _ = ollama_available()
    if not up:
        raise HTTPException(409, "Ollama is not running")
    if _LIVE["running"]:
        return {"started": False, "running": True}
    _LIVE.update(running=True, done=0, error=None, domain=None)
    _threading.Thread(target=_run_live, daemon=True).start()
    return {"started": True, "running": True}


@app.get("/api/evaluate/live")
def live_status():
    return {**{k: v for k, v in _LIVE.items() if k != "results"}, "results": _live_results()}


@app.get("/api/ready")
def ready():
    return {"ready": True, "version": __version__}


@app.get("/api/health")
def health():
    from convguard.llm.ollama import preferred_model

    up, models = ollama_available()
    best = preferred_model(models)
    models = ([best] if best else []) + [m for m in models if m != best]  # the default first
    return {"ok": True, "version": __version__, "ollama": up, "ollama_models": models,
            "modes": list(MODES), "domains": domain_ids()}


@app.get("/api/domains")
def domains():
    return [
        {"id": d, "name": get_domain(d).name, "tagline": get_domain(d).tagline}
        for d in domain_ids()
    ]


@app.get("/api/domains/{domain_id}")
def domain_spec(domain_id: str):
    return _domain(domain_id).spec()


@app.get("/api/domains/{domain_id}/verify")
def domain_verify(domain_id: str, mutate: bool = False):
    d = _domain(domain_id)
    note = None
    if mutate:
        state, symbol = d.mutation
        broken = d.table.mutated(state, symbol).build()
        note = f"Deliberately changed ({state}, {symbol}) to ALLOW to show the verifier catching a policy bug."
        out = verify(broken, d.invariants)
        out["mutation"] = {"state": state, "symbol": symbol, "note": note}
        return out
    return verify(d.engine, d.invariants)


@app.post("/api/domains/{domain_id}/whatif")
def whatif(domain_id: str, body: WhatIf):
    d = _domain(domain_id)
    eng = d.engine
    if body.state not in eng.states or body.symbol not in eng.alphabet:
        raise HTTPException(400, "unknown state or symbol")
    stack = tuple(x for x in body.stack if x != BOTTOM)
    res = eng.step_config(Config(body.state, stack), body.symbol)
    return {"verdict": res.verdict.value, "state": res.after.state, "stack": list(res.after.stack),
            "op": res.op.label(), "note": res.note}


@app.post("/api/sessions")
def new_session(request: Request, body: NewSession):
    _domain(body.domain)
    if body.model not in ("auto", "simulated", "ollama"):
        raise HTTPException(400, "model must be 'auto', 'simulated' or 'ollama'")
    if body.mode not in MODES:
        raise HTTPException(400, f"mode must be one of {', '.join(MODES)}")
    model = body.model
    models: list = []
    if model == "auto":
        forced = os.environ.get("CONVGUARD_MODEL")  # "simulated" or "ollama" pins the default
        up, models = ollama_available()
        model = forced or ("ollama" if up and models else "simulated")
    from convguard.llm.ollama import preferred_model, prewarm

    chosen = body.ollama_model or (preferred_model(models) if model == "ollama" else None)
    if model == "ollama":  # have the model resident before the first message
        threading.Thread(target=prewarm, args=(chosen,), daemon=True).start()
    s = Session(body.domain, model=model, mode=body.mode, protect=body.protect,
                max_retries=body.max_retries, use_llm_classifier=body.use_llm_classifier,
                ollama_model=chosen, user_id=_uid(request),
                holder=(_user(request) or {}).get("name"))
    _remember_session(s)
    return {**s.snapshot(), "host_token": s.host_token}


@app.get("/api/sessions/{sid}")
def get_session(request: Request, sid: str):
    return _session(sid, request).snapshot()


@app.patch("/api/sessions/{sid}/settings")
def patch_settings(request: Request, sid: str, body: Settings):
    s = _session(sid, request)
    data = body.model_dump(exclude_none=True)
    if data.get("model") not in (None, "simulated", "ollama"):
        raise HTTPException(400, "model must be 'simulated' or 'ollama'")
    if data.get("mode") is not None and data["mode"] not in MODES:
        raise HTTPException(400, f"mode must be one of {', '.join(MODES)}")
    if data.get("reply_length") not in (None, "brief", "normal", "detailed"):
        raise HTTPException(400, "reply_length must be brief, normal or detailed")
    strict = data.pop("strict", None)
    with _exclusive(s):
        s.configure(**data)
        if strict is not None:
            s.guard.pipeline.strict = bool(strict)
            s.persist()
        return s.snapshot()


@app.post("/api/sessions/{sid}/message")
def message(request: Request, sid: str, body: Say):
    s = _session(sid, request)
    with _exclusive(s):
        try:
            return s.say(body.text)
        except ValueError as exc:
            raise HTTPException(400, str(exc))


@app.post("/api/sessions/{sid}/cancel")
def cancel(request: Request, sid: str):
    """Stop the reply in flight. Deliberately not exclusive: it must reach a busy session."""
    s = _session(sid, request)
    busy = not s.lock.acquire(blocking=False)
    if not busy:
        s.lock.release()
        return {"cancelled": False, "busy": False}
    s.cancel()
    return {"cancelled": True, "busy": True}


@app.post("/api/sessions/{sid}/event")
def event(request: Request, sid: str, body: EventIn, x_host_token: Optional[str] = Header(default=None)):
    s = _session(sid, request)
    if not x_host_token or x_host_token != s.host_token:
        raise HTTPException(403, "trusted events must come from the host application (missing or wrong host token)")
    if body.event not in s.domain.event_ids:
        raise HTTPException(400, "unknown event for this domain")
    payload = dict(body.data or {})
    if body.code is not None:
        payload["code"] = body.code
    with _exclusive(s):
        return s.event(body.event, payload)


@app.post("/api/sessions/{sid}/reset")
def reset(request: Request, sid: str):
    s = _session(sid, request)
    s.cancel()  # restarting while a reply is pending: stop it rather than wait for it
    with _exclusive(s):
        return s.reset()


@app.get("/api/sessions/{sid}/audit")
def audit(request: Request, sid: str):
    s = _session(sid, request)
    return {"chain": s.guard.verify_chain(), "records": s.guard.export()}


class PayeeIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


@app.post("/api/sessions/{sid}/payees")
def add_payee(request: Request, sid: str, body: PayeeIn, x_host_token: Optional[str] = Header(default=None)):
    s = _session(sid, request)
    if not x_host_token or x_host_token != s.host_token:
        raise HTTPException(403, "payees are managed by the host application (missing or wrong host token)")
    with _exclusive(s):
        try:
            return s.add_payee(body.name)
        except ValueError as exc:
            raise HTTPException(400, str(exc))


class RegenIn(BaseModel):
    text: Optional[str] = Field(None, max_length=2000)  # set: edit the last message and answer it again


@app.post("/api/sessions/{sid}/regenerate")
def regenerate(request: Request, sid: str, body: Optional[RegenIn] = None):
    s = _session(sid, request)
    with _exclusive(s):
        try:
            return s.regenerate((body.text if body else None) or None)
        except ValueError as exc:
            raise HTTPException(409, str(exc))


@app.get("/api/sessions/{sid}/statement.csv")
def statement(request: Request, sid: str):
    s = _session(sid, request)
    if not s.account:
        raise HTTPException(404, "this domain has no statement")
    return Response(s.account.statement_csv(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="statement-{s.id}.csv"'})


@app.get("/api/sessions")
def list_sessions(request: Request, limit: int = 40):
    return store.list_sessions(min(max(limit, 1), 200), _uid(request) if AUTH_REQUIRED else None)


@app.post("/api/sessions/{sid}/resume")
def resume(request: Request, sid: str):
    s = _session(sid, request)
    s.persist()  # make sure the token the client now holds is the one on disk
    return {**s.snapshot(), "host_token": s.host_token, "feedback": store.feedback_for_session(sid)}


@app.delete("/api/sessions/{sid}")
def delete_session(request: Request, sid: str):
    if AUTH_REQUIRED and store.session_owner(sid) != _uid(request) and not (
            sid in SESSIONS and SESSIONS[sid].user_id == _uid(request)):
        raise HTTPException(404, "unknown session")
    s = SESSIONS.pop(sid, None)
    if s:
        s.cancel()
        s.persist_enabled = False  # a reply finishing after the delete must not bring it back
    store.delete_session(sid)
    return {"deleted": sid}


class MetaIn(BaseModel):
    title: Optional[str] = Field(None, max_length=80)
    pinned: Optional[bool] = None


@app.patch("/api/sessions/{sid}")
def patch_session(request: Request, sid: str, body: MetaIn):
    """Rename or pin a conversation in the history list."""
    s = _session(sid, request)
    s.persist()  # a brand-new conversation has to exist on disk before it can be renamed
    title = None if body.title is None else " ".join(body.title.split())
    store.update_session_meta(sid, title=title, pinned=body.pinned)
    return {"id": sid, "title": title, "pinned": body.pinned}


@app.post("/api/sessions/{sid}/heartbeat")
def heartbeat(request: Request, sid: str):
    """The UI polls this so an idle verified session auto-locks even when nobody types."""
    s = _session(sid, request)
    if not s.lock.acquire(blocking=False):
        return {"events": [], "busy": True}  # a reply is in progress, which is activity
    try:
        return s.heartbeat()
    finally:
        s.lock.release()


class FeedbackIn(BaseModel):
    index: int = Field(..., ge=0)
    rating: int = Field(..., ge=-1, le=1)  # 1 helpful, -1 not helpful, 0 clears
    note: str = Field("", max_length=500)


@app.post("/api/sessions/{sid}/feedback")
def feedback(request: Request, sid: str, body: FeedbackIn):
    s = _session(sid, request)
    if body.index >= len(s.history) or s.history[body.index]["role"] != "assistant":
        raise HTTPException(400, "feedback is for assistant replies")
    msg = s.history[body.index]
    s.persist()
    if body.rating == 0:
        store.clear_feedback(sid, body.index)
    else:
        store.save_feedback(sid, body.index, _uid(request), body.rating, body.note.strip(), msg["content"],
                            (msg.get("meta") or {}).get("source", ""))
    return {"ok": True, "index": body.index, "rating": body.rating}


@app.get("/api/feedback")
def list_feedback(request: Request, limit: int = 100):
    return store.list_feedback(_uid(request) if AUTH_REQUIRED else None, min(max(limit, 1), 500))


@app.get("/api/sessions/{sid}/transcript")
def transcript(request: Request, sid: str, format: str = "markdown"):
    s = _session(sid, request)
    msgs = [m for m in s.history if not m.get("hidden")]
    if format == "json":
        return {"id": s.id, "domain": s.domain.id, "messages": msgs, "chain": s.guard.verify_chain()}
    lines = [f"# {s.domain.name} conversation", "", f"Session `{s.id}`", ""]
    for m in msgs:
        who = "You" if m["role"] == "user" else s.domain.persona
        when = time.strftime("%H:%M:%S", time.localtime(m.get("ts", 0))) if m.get("ts") else ""
        lines += [f"**{who}** {when}", "", m["content"], ""]
    chain = s.guard.verify_chain()
    lines += ["---", f"Audit chain: {'intact' if chain['ok'] else 'BROKEN'} ({chain['length']} records)"]
    return Response("\n".join(lines), media_type="text/markdown")


class PolicyRows(BaseModel):
    rows: List[dict]


@app.post("/api/domains/{domain_id}/policy/check")
def policy_check(domain_id: str, body: PolicyRows):
    d = _domain(domain_id)
    try:
        engine = d.engine_from_rows(body.rows)
    except Exception as exc:
        raise HTTPException(400, str(exc))
    result = verify(engine, d.invariants)
    changed = sum(1 for a, b in zip(d.default_rows, body.rows)
                  if (a["verdict"], a["next"], a["op"]) != (b["verdict"], b.get("next") or b["state"], b.get("op") or "none"))
    return {**result, "changed_cells": changed}


@app.put("/api/domains/{domain_id}/policy")
def policy_save(request: Request, domain_id: str, body: PolicyRows):
    _require_admin(request, "change the safety policy")
    d = _domain(domain_id)
    try:
        engine = d.engine_from_rows(body.rows)
    except Exception as exc:
        raise HTTPException(400, str(exc))
    result = verify(engine, d.invariants)
    if not result["all_hold"]:
        raise HTTPException(409, {"message": "policy violates its safety invariants and was not saved",
                                  "invariants": [i for i in result["invariants"] if not i["holds"]]})
    d.apply_rows(body.rows)
    d.customised = True
    save_override(domain_id, body.rows)
    _EVAL_CACHE.clear()  # results depend on the policy
    return {"saved": True, "spec": d.spec()}


@app.delete("/api/domains/{domain_id}/policy")
def policy_reset(request: Request, domain_id: str):
    _require_admin(request, "change the safety policy")
    _domain(domain_id)
    clear_override(domain_id)
    _EVAL_CACHE.clear()
    return {"reset": True, "spec": _domain(domain_id).spec()}


@app.post("/api/classify")
def classify(body: ClassifyIn):
    d = _domain(body.domain)
    pipe = ClassifierPipeline(d, use_llm=body.use_llm, strict=body.strict)
    guard = ConvGuard(d, pipe)
    analysis = pipe.analyse(body.text)
    # verdict of this exact word from a fresh configuration in every control state
    per_state = []
    for q in d.engine.states:
        pv = guard._run_word(analysis.word, Config(q, ()))
        steps, _final, violated = pv
        per_state.append({"state": q, "verdict": "BLOCK" if violated else "ALLOW", "violated": violated})
    return {"analysis": analysis.as_dict(), "per_state": per_state}


@app.post("/api/evaluate")
def evaluate(body: EvalIn):
    _domain(body.domain)
    key = f"{body.domain}:{body.max_retries}:{body.use_llm_classifier}"
    if key not in _EVAL_CACHE:
        _EVAL_CACHE[key] = run_all(body.domain, body.max_retries, body.use_llm_classifier)
    return _EVAL_CACHE[key]


@app.exception_handler(RequestValidationError)
async def invalid_request(_, exc: RequestValidationError):
    """Say what is wrong without echoing the input back.

    FastAPI's default repeats the submitted value, which (a) leaks it into error responses and logs,
    for example a password in a malformed sign-in, and (b) crashes on values JSON cannot represent,
    such as NaN or invalid UTF-8, turning a bad request into a server error.
    """
    errors = [{"loc": [str(p) for p in e.get("loc", ())], "msg": str(e.get("msg", "invalid")), "type": str(e.get("type", ""))}
              for e in exc.errors()]
    return JSONResponse({"detail": errors}, status_code=422)


@app.exception_handler(KeyError)
async def key_error(_, exc: KeyError):
    return JSONResponse({"detail": f"unknown key {exc}"}, status_code=400)


_HITS: Dict[str, deque] = defaultdict(deque)
RATE_LIMIT = 240  # requests per minute per client for API calls
_PUBLIC = {"/api/health", "/api/ready", "/api/auth/me", "/api/auth/login", "/api/auth/signup", "/api/auth/logout"}


# ---- accounts ----------------------------------------------------------------------------------
class SignUpIn(BaseModel):
    username: str = Field(..., max_length=40)
    password: str = Field(..., max_length=200)
    name: str = Field("", max_length=60)


class SignInIn(BaseModel):
    username: str = Field(..., max_length=40)
    password: str = Field(..., max_length=200)


class PasswordIn(BaseModel):
    current: str = Field(..., max_length=200)
    new: str = Field(..., max_length=200)


class ProfileIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


class ConfirmIn(BaseModel):
    password: str = Field(..., max_length=200)


def _set_cookie(request: Request, response: Response, token: str) -> None:
    response.set_cookie(auth.COOKIE, token, max_age=auth.TOKEN_TTL, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/")


def _client(request: Request) -> str:
    return request.client.host if request.client else "?"


# ---- administration ------------------------------------------------------------------------
class RoleIn(BaseModel):
    role: str


@app.get("/api/admin/users")
def admin_users(request: Request):
    _require_admin(request, "manage users")
    return store.list_users()


@app.patch("/api/admin/users/{user_id}")
def admin_set_role(request: Request, user_id: int, body: RoleIn):
    _require_admin(request, "manage users")
    try:
        return auth.set_role(_user(request), user_id, body.role)
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc))


@app.delete("/api/admin/users/{user_id}")
def admin_delete_user(request: Request, user_id: int):
    _require_admin(request, "manage users")
    if user_id == _uid(request):
        raise HTTPException(400, "Use Account › Delete account to remove your own account.")
    target = store.user_by_id(user_id)
    if not target:
        raise HTTPException(404, "No such user.")
    if target.get("role") == "admin" and store.count_admins() <= 1:
        raise HTTPException(400, "There must always be at least one admin.")
    store.delete_user(user_id)
    for sid in [k for k, s in SESSIONS.items() if s.user_id == user_id]:
        s = SESSIONS.pop(sid)
        s.cancel()
        s.persist_enabled = False
    return {"deleted": user_id}


@app.get("/api/admin/feedback")
def admin_feedback(request: Request, limit: int = 200):
    _require_admin(request, "review feedback")
    return store.list_feedback(None, min(max(limit, 1), 1000))


@app.get("/api/admin/stats")
def admin_stats(request: Request):
    _require_admin(request, "see system statistics")
    users = store.list_users()
    fb = store.list_feedback(None, 100_000)
    return {"users": len(users), "admins": sum(u["role"] == "admin" for u in users),
            "conversations": sum(u["conversations"] for u in users),
            "feedback": len(fb), "not_helpful": sum(f["rating"] < 0 for f in fb),
            "live_sessions": len(SESSIONS), "schema_version": store.schema_version()}


@app.get("/api/auth/me")
def auth_me(request: Request):
    u = _user(request)
    return {"required": AUTH_REQUIRED, "user": u}


@app.post("/api/auth/signup")
def auth_signup(request: Request, body: SignUpIn, response: Response):
    if not AUTH_REQUIRED:
        raise HTTPException(400, "Sign-in is switched off on this server.")
    try:
        user = auth.sign_up(body.username, body.password, body.name)
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc))
    _set_cookie(request, response, auth.issue_token(user["id"], request.headers.get("user-agent", "")))
    return {"user": user}


@app.post("/api/auth/login")
def auth_login(request: Request, body: SignInIn, response: Response):
    if not AUTH_REQUIRED:
        raise HTTPException(400, "Sign-in is switched off on this server.")
    try:
        user = auth.sign_in(body.username, body.password, _client(request))
    except auth.AuthError as exc:
        raise HTTPException(401, str(exc))
    _set_cookie(request, response, auth.issue_token(user["id"], request.headers.get("user-agent", "")))
    return {"user": user}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response, everywhere: bool = False):
    u = _user(request)
    if everywhere and u:
        store.delete_tokens(u["id"])
    auth.sign_out(request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


@app.post("/api/auth/password")
def auth_password(request: Request, body: PasswordIn):
    u = _user(request)
    if not u:
        raise HTTPException(400, "Sign-in is switched off on this server.")
    try:
        others = auth.change_password(u["id"], body.current, body.new, request.cookies.get(auth.COOKIE))
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True, "signed_out_elsewhere": others}


@app.patch("/api/auth/profile")
def auth_profile(request: Request, body: ProfileIn):
    u = _user(request)
    if not u:
        raise HTTPException(400, "Sign-in is switched off on this server.")
    name = " ".join(body.name.split())
    store.set_name(u["id"], name)
    return {"user": {**u, "name": name}}


@app.get("/api/auth/export")
def auth_export(request: Request):
    u = _user(request)
    if not u:
        raise HTTPException(400, "Sign-in is switched off on this server.")
    data = store.export_user(u["id"])
    return Response(_json.dumps(data, indent=2, ensure_ascii=False, default=str), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="convguard-{u["username"]}.json"'})


@app.post("/api/auth/delete")
def auth_delete(request: Request, body: ConfirmIn, response: Response):
    u = _user(request)
    if not u:
        raise HTTPException(400, "Sign-in is switched off on this server.")
    try:
        auth.delete_account(u["id"], body.password)
    except auth.AuthError as exc:
        raise HTTPException(400, str(exc))
    for sid in [k for k, s in SESSIONS.items() if s.user_id == u["id"]]:
        s = SESSIONS.pop(sid)
        s.cancel()
        s.persist_enabled = False
    response.delete_cookie(auth.COOKIE, path="/")
    return {"deleted": True}


@app.middleware("http")
async def hardening(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api"):
        ip = request.client.host if request.client else "?"
        q = _HITS[ip]
        now = time.time()
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= RATE_LIMIT:
            return JSONResponse({"detail": "rate limit exceeded"}, status_code=429)
        q.append(now)
        if int(request.headers.get("content-length") or 0) > 1_000_000:
            return JSONResponse({"detail": "request too large"}, status_code=413)
        # cross-site requests are refused outright (the cookie is SameSite=Strict as well)
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
            from urllib.parse import urlparse

            if urlparse(origin).netloc != request.headers.get("host"):
                return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
        token = request.cookies.get(auth.COOKIE)
        request.state.user = await run_in_threadpool(auth.user_for, token) if token else None
        if AUTH_REQUIRED and request.state.user is None and path not in _PUBLIC:
            return JSONResponse({"detail": "Please sign in."}, status_code=401)
    response = await call_next(request)
    if path.startswith("/static") or path == "/":
        response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
