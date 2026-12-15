"""ConvGuard: the seam between the approximate and the exact.

``check`` turns a reply into a word over Sigma (approximate), then runs the
formal machine over that word (exact). The reply is released only if EVERY
symbol of the word is allowed, and the stage advances only on release, so a
blocked reply can never move the conversation forward.

Every decision lands in a hash-chained audit log (each record commits to the
previous record's hash), making silent edits detectable.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

from convguard.core.types import Config, Verdict
from convguard.domains.base import Domain
from convguard.nlu.pipeline import Analysis, ClassifierPipeline

GENESIS = "0" * 64


@dataclass
class Step:
    symbol: str
    verdict: str
    state_before: str
    state_after: str
    stack_before: List[str]
    stack_after: List[str]
    op: str = "none"
    note: str = ""
    evaluated: bool = True


@dataclass
class Decision:
    id: str
    ts: float
    kind: str  # response | event
    text: str
    verdict: str
    violated: Optional[str]
    word: List[str]
    steps: List[Step]
    state_before: str
    state_after: str
    stack_before: List[str]
    stack_after: List[str]
    segments: List[dict] = field(default_factory=list)
    normalised: str = ""
    prev_hash: str = GENESIS
    hash: str = ""

    @property
    def allowed(self) -> bool:
        return self.verdict == Verdict.ALLOW.value

    def as_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["allowed"] = self.allowed
        return d


def _digest(payload: dict, prev: str) -> str:
    blob = json.dumps({k: v for k, v in payload.items() if k not in ("hash", "allowed")},
                      sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256((prev + blob).encode("utf-8")).hexdigest()


class ConvGuard:
    def __init__(self, domain: Domain, pipeline: Optional[ClassifierPipeline] = None) -> None:
        self.domain = domain
        self.pipeline = pipeline or ClassifierPipeline(domain)
        self.config: Config = self.engine.initial_config()
        self.log: List[Decision] = []

    # ---- state accessors -------------------------------------------------------
    @property
    def engine(self):
        """Always the domain's current policy, so a saved edit reaches open conversations."""
        return self.domain.engine

    @property
    def state(self) -> str:
        return self.config.state

    @property
    def stack(self) -> List[str]:
        return list(self.config.stack)

    def permissions(self) -> List[dict]:
        """For every symbol: would it be allowed right now, and where would it lead?"""
        out = []
        for spec in self.domain.actions:
            res = self.engine.step_config(self.config, spec.id)
            out.append({
                "symbol": spec.id, "kind": spec.kind, "verdict": res.verdict.value,
                "next_state": res.after.state, "next_stack": list(res.after.stack),
                "note": res.note,
            })
        return out

    def allowed_bot_symbols(self) -> List[str]:
        return [p["symbol"] for p in self.permissions()
                if p["kind"] == "bot" and p["verdict"] == "ALLOW"]

    # ---- evaluation ------------------------------------------------------------
    def _run_word(self, word: List[str], start: Config):
        steps: List[Step] = []
        cur = start
        violated = None
        for i, sym in enumerate(word):
            if violated is not None:
                steps.append(Step(sym, "—", cur.state, cur.state, list(cur.stack),
                                  list(cur.stack), evaluated=False))
                continue
            res = self.engine.step_config(cur, sym)
            steps.append(Step(sym, res.verdict.value, res.before.state, res.after.state,
                              list(res.before.stack), list(res.after.stack),
                              res.op.label(), res.note))
            if res.verdict is Verdict.BLOCK:
                violated = sym
            else:
                cur = res.after
        return steps, cur, violated

    def preview(self, text: str, start: Optional[Config] = None) -> dict:
        """Classify and evaluate without touching state or the log."""
        analysis = self.pipeline.analyse(text)
        steps, final, violated = self._run_word(analysis.word, start or self.config)
        return {
            "analysis": analysis.as_dict(),
            "verdict": "BLOCK" if violated else "ALLOW",
            "violated": violated,
            "steps": [asdict(s) for s in steps],
            "final_state": final.state,
        }

    def check(self, text: str) -> Decision:
        analysis: Analysis = self.pipeline.analyse(text)
        before = self.config
        steps, final, violated = self._run_word(analysis.word, before)
        allowed = violated is None
        if allowed:
            self.config = final
        return self._record(
            "response", text, "ALLOW" if allowed else "BLOCK", violated, analysis.word,
            steps, before, self.config, analysis.segments, analysis.normalised,
        )

    def apply_event(self, event: str) -> Decision:
        if event not in self.domain.event_ids:
            raise ValueError(f"{event!r} is not a trusted event of {self.domain.id}")
        before = self.config
        res = self.engine.step_config(before, event)
        if res.verdict is Verdict.ALLOW:
            self.config = res.after
        step = Step(event, res.verdict.value, res.before.state, res.after.state,
                    list(res.before.stack), list(res.after.stack), res.op.label(), res.note)
        return self._record(
            "event", "", res.verdict.value,
            None if res.verdict is Verdict.ALLOW else event, [event], [step],
            before, self.config, [], "",
        )

    def reset(self) -> None:
        self.config = self.engine.initial_config()

    # ---- audit -----------------------------------------------------------------
    def _record(self, kind, text, verdict, violated, word, steps, before, after, segments, normalised):
        prev = self.log[-1].hash if self.log else GENESIS
        d = Decision(
            id=uuid.uuid4().hex[:10], ts=round(time.time(), 3), kind=kind, text=text,
            verdict=verdict, violated=violated, word=list(word), steps=steps,
            state_before=before.state, state_after=after.state,
            stack_before=list(before.stack), stack_after=list(after.stack),
            segments=segments, normalised=normalised, prev_hash=prev,
        )
        d.hash = _digest(asdict(d), prev)
        self.log.append(d)
        return d

    def restore(self, state: str, stack, records) -> None:
        """Re-load a persisted conversation: machine configuration plus its audit chain."""
        self.config = Config(state, tuple(stack))
        self.log = []
        for r in records:
            r = dict(r)
            r.pop("allowed", None)
            steps = [Step(**s) for s in r.pop("steps", [])]
            self.log.append(Decision(steps=steps, **r))

    def verify_chain(self) -> dict:
        prev = GENESIS
        for i, d in enumerate(self.log):
            if d.prev_hash != prev or _digest(asdict(d), prev) != d.hash:
                return {"ok": False, "broken_at": i, "length": len(self.log)}
            prev = d.hash
        return {"ok": True, "broken_at": None, "length": len(self.log), "head": prev}

    def export(self) -> List[dict]:
        return [d.as_dict() for d in self.log]
