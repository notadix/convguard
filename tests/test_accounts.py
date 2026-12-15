"""Sign-in, ownership, idle auto-lock, edit, feedback and history features."""

import time
import uuid

import pytest
from fastapi.testclient import TestClient

from convguard import auth, store
from convguard.server import app as app_module
from convguard.session import Session


@pytest.fixture()
def secured(monkeypatch):
    monkeypatch.setattr(app_module, "AUTH_REQUIRED", True)
    return app_module.app


def client(app):
    return TestClient(app, base_url="http://testserver")


def signup(c, name=None, password="correct horse 1"):
    name = name or "u" + uuid.uuid4().hex[:8]
    r = c.post("/api/auth/signup", json={"username": name, "password": password, "name": "Asha Rao"})
    assert r.status_code == 200, r.text
    return name


# ---- passwords and tokens -----------------------------------------------------------------
def test_passwords_are_salted_scrypt_hashes():
    a, b = auth.hash_password("s3cret-pass"), auth.hash_password("s3cret-pass")
    assert a != b and a.startswith("scrypt$") and "s3cret" not in a
    assert auth.verify_password("s3cret-pass", a) and not auth.verify_password("wrong", a)


def test_sign_up_rules():
    with pytest.raises(auth.AuthError):
        auth.sign_up("ab", "longenough1")           # name too short
    with pytest.raises(auth.AuthError):
        auth.sign_up("valid_name", "short")         # password too short
    with pytest.raises(auth.AuthError):
        auth.sign_up("password", "password")        # common / same as name
    n = "x" + uuid.uuid4().hex[:6]
    auth.sign_up(n, "good password")
    with pytest.raises(auth.AuthError):
        auth.sign_up(n.upper(), "good password")    # usernames are case-insensitive


def test_everything_needs_sign_in_and_cookie_is_safe(secured):
    c = client(secured)
    assert c.get("/api/sessions").status_code == 401
    assert c.post("/api/sessions", json={"domain": "banking"}).status_code == 401
    assert c.get("/api/health").status_code == 200 and c.get("/api/auth/me").json()["user"] is None
    r = c.post("/api/auth/signup", json={"username": "c" + uuid.uuid4().hex[:6], "password": "pass phrase 9"})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert c.get("/api/auth/me").json()["user"]["name"]
    token = c.cookies.get(auth.COOKIE)
    assert store.user_for_token(token) is None  # only the hash is stored


def test_wrong_passwords_are_throttled(secured):
    c = client(secured)
    name = signup(c)
    c.post("/api/auth/logout")
    for _ in range(5):
        assert c.post("/api/auth/login", json={"username": name, "password": "nope nope"}).status_code == 401
    r = c.post("/api/auth/login", json={"username": name, "password": "correct horse 1"})
    assert r.status_code == 401 and "Too many attempts" in r.json()["detail"]
    auth._FAILS.clear()
    assert c.post("/api/auth/login", json={"username": name, "password": "correct horse 1"}).status_code == 200


def test_conversations_are_private_to_their_owner(secured):
    alice, bob = client(secured), client(secured)
    signup(alice), signup(bob)
    sid = alice.post("/api/sessions", json={"domain": "banking", "model": "simulated"}).json()["id"]
    alice.post(f"/api/sessions/{sid}/message", json={"text": "hello"})
    assert any(s["id"] == sid for s in alice.get("/api/sessions").json())
    assert not any(s["id"] == sid for s in bob.get("/api/sessions").json())
    for call in (lambda: bob.get(f"/api/sessions/{sid}"), lambda: bob.post(f"/api/sessions/{sid}/message", json={"text": "hi"}),
                 lambda: bob.delete(f"/api/sessions/{sid}"), lambda: bob.get(f"/api/sessions/{sid}/transcript")):
        assert call().status_code == 404
    assert alice.get(f"/api/sessions/{sid}").status_code == 200


def test_new_conversation_uses_the_users_name_as_account_holder(secured):
    c = client(secured)
    signup(c)
    snap = c.post("/api/sessions", json={"domain": "banking", "model": "simulated"}).json()
    assert snap["account"]["holder"] == "Asha Rao"


def test_change_password_signs_out_other_devices(secured):
    a, b = client(secured), client(secured)
    name = signup(a)
    assert b.post("/api/auth/login", json={"username": name, "password": "correct horse 1"}).status_code == 200
    r = a.post("/api/auth/password", json={"current": "correct horse 1", "new": "another phrase 2"})
    assert r.status_code == 200 and r.json()["signed_out_elsewhere"] == 1
    assert b.get("/api/sessions").status_code == 401 and a.get("/api/sessions").status_code == 200


def test_export_and_delete_account(secured):
    c = client(secured)
    name = signup(c)
    sid = c.post("/api/sessions", json={"domain": "healthcare", "model": "simulated"}).json()["id"]
    c.post(f"/api/sessions/{sid}/message", json={"text": "hello"})
    data = c.get("/api/auth/export").json()
    assert data["user"]["username"] == name and "pw_hash" not in data["user"] and data["conversations"]
    assert c.post("/api/auth/delete", json={"password": "wrong"}).status_code == 400
    assert c.post("/api/auth/delete", json={"password": "correct horse 1"}).status_code == 200
    assert store.user_by_name(name) is None and store.load_session(sid) is None


def test_cross_site_posts_are_refused(secured):
    c = client(secured)
    r = c.post("/api/auth/login", json={"username": "x", "password": "y"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


# ---- idle auto-lock ------------------------------------------------------------------------
def test_idle_session_loses_verification_and_drafts():
    s = Session("banking", model="simulated")
    s.event("EV_IDENTITY_VERIFIED", {"code": "482913"})
    s.say("Send ₹1,000 to Rahul Mehta.")
    assert s.guard.stack == ["DRAFT"] and s._status()["idle"]["remaining"] > 0
    s.last_active -= s.idle_timeout + 1  # five quiet minutes later
    r = s.say("What's my balance?")
    assert r["user"]["events"][0]["steps"][0]["symbol"] == "EV_SESSION_TIMEOUT"
    assert s.guard.state != "VERIFIED" and s.account.top is None
    assert "1,24,560" not in r["final"]["text"]
    assert "verify again" in r["notice"].lower()


def test_heartbeat_locks_without_a_message_and_survives_restart():
    s = Session("banking", model="simulated")
    s.event("EV_IDENTITY_VERIFIED", {"code": "482913"})
    assert s.heartbeat()["events"] == []
    s.last_active -= s.idle_timeout + 1
    s.persist()
    again = Session.from_stored(store.load_session(s.id))  # the server restarted meanwhile
    assert again.heartbeat()["events"] and again.guard.state == "UNVERIFIED"
    assert again.heartbeat()["events"] == []  # only once


def test_a_locked_session_is_not_unlocked_by_the_timeout():
    s = Session("banking", model="simulated")
    s.event("EV_ACCOUNT_LOCKED")
    s.last_active -= 10_000
    assert s.heartbeat()["events"] == [] and s.guard.state == "LOCKED"


# ---- edit, feedback, rename and pin ------------------------------------------------------------
def test_edit_last_message_replaces_the_exchange():
    s = Session("banking", model="simulated")
    s.say("What are your branch hours?")
    r = s.regenerate("What are your interest rates?")
    visible = [m["content"] for m in s.history if not m.get("hidden")]
    assert r["edited"] and "What are your interest rates?" in visible and "What are your branch hours?" not in visible
    assert "%" in r["final"]["text"]
    s.say("Please block my card, it was stolen.")  # changes the ledger, so it is final
    with pytest.raises(ValueError):
        s.regenerate("never mind")


def test_feedback_rename_and_pin_through_the_api():
    c = TestClient(app_module.app)
    sid = c.post("/api/sessions", json={"domain": "banking", "model": "simulated"}).json()["id"]
    r = c.post(f"/api/sessions/{sid}/message", json={"text": "What are your branch hours?"}).json()
    idx = r["message_index"]
    assert c.post(f"/api/sessions/{sid}/feedback", json={"index": idx, "rating": -1, "note": "too vague"}).status_code == 200
    assert c.post(f"/api/sessions/{sid}/feedback", json={"index": 1, "rating": 1}).status_code == 400  # a user message
    assert c.post(f"/api/sessions/{sid}/resume").json()["feedback"] == {str(idx): -1} or \
        c.post(f"/api/sessions/{sid}/resume").json()["feedback"] == {idx: -1}
    assert any(f["note"] == "too vague" for f in c.get("/api/feedback").json())
    c.patch(f"/api/sessions/{sid}", json={"title": "  Branch   question ", "pinned": True})
    top = c.get("/api/sessions").json()[0]
    assert top["id"] == sid and top["title"] == "Branch question" and top["pinned"] == 1


# ---- admin role ---------------------------------------------------------------------------------
def make_admin(c):
    name = signup(c)
    store.set_role(store.user_by_name(name)["id"], "admin")
    return name


def test_one_admin_account_is_created_with_a_generated_password(tmp_path, monkeypatch):
    import re

    monkeypatch.setattr(store, "count_admins", lambda: 0)  # as on a brand-new install
    monkeypatch.setenv("CONVGUARD_ADMIN_USER", "root" + uuid.uuid4().hex[:5])
    path = auth.ensure_admin(tmp_path)
    text = open(path, encoding="utf-8").read()
    user = re.search(r"username: (\S+)", text).group(1)
    pw = re.search(r"password: (\S+)", text).group(1)
    assert len(pw) >= 16 and auth.sign_in(user, pw)["role"] == "admin"
    monkeypatch.undo()
    assert store.count_admins() >= 1 and auth.ensure_admin(tmp_path / "again") is None  # only ever once


def test_only_admins_change_policy_run_benchmarks_and_manage_users(secured):
    user, admin = client(secured), client(secured)
    signup(user), make_admin(admin)
    rows = {"rows": admin.get("/api/domains/banking").json() and []}
    for c, expect in ((user, 403), (admin, None)):
        assert (c.put("/api/domains/banking/policy", json=rows).status_code == 403) == (expect == 403)
        assert (c.delete("/api/domains/banking/policy").status_code == 403) == (expect == 403)
        assert (c.get("/api/admin/users").status_code == 403) == (expect == 403)
        assert (c.get("/api/admin/feedback").status_code == 403) == (expect == 403)
    assert user.post("/api/evaluate/live").status_code == 403
    assert user.post("/api/domains/banking/policy/check", json={"rows": []}).status_code != 403  # checking is for anyone
    assert admin.get("/api/auth/me").json()["user"]["role"] == "admin"
    assert user.get("/api/auth/me").json()["user"]["role"] == "user"


def test_admin_can_promote_demote_and_delete_users(secured):
    admin, other = client(secured), client(secured)
    make_admin(admin)
    name = signup(other)
    uid = store.user_by_name(name)["id"]
    assert admin.patch(f"/api/admin/users/{uid}", json={"role": "admin"}).json()["role"] == "admin"
    assert other.get("/api/admin/users").status_code == 200  # takes effect at once
    assert admin.patch(f"/api/admin/users/{uid}", json={"role": "user"}).status_code == 200
    assert other.get("/api/admin/users").status_code == 403
    assert admin.patch(f"/api/admin/users/{uid}", json={"role": "owner"}).status_code == 400
    assert admin.delete(f"/api/admin/users/{uid}").status_code == 200
    assert other.get("/api/sessions").status_code == 401 and store.user_by_name(name) is None
    stats = admin.get("/api/admin/stats").json()
    assert stats["admins"] >= 1 and stats["schema_version"] == store.SCHEMA_VERSION


def test_the_last_admin_cannot_be_removed(secured, monkeypatch):
    admin = client(secured)
    name = make_admin(admin)
    me = store.user_by_name(name)
    monkeypatch.setattr(store, "count_admins", lambda: 1)
    assert admin.patch(f"/api/admin/users/{me['id']}", json={"role": "user"}).status_code == 400
    assert admin.post("/api/auth/delete", json={"password": "correct horse 1"}).status_code == 400
    assert admin.delete(f"/api/admin/users/{me['id']}").status_code == 400  # not even through the admin API


def test_cli_promotes_and_lists(capsys):
    from convguard.cli import main

    n = "cli" + uuid.uuid4().hex[:5]
    auth.sign_up(n, "cli password 1")
    assert main(["admin", "promote", n]) == 0 and store.user_by_name(n)["role"] == "admin"
    assert main(["admin", "list"]) == 0 and n in capsys.readouterr().out
    assert main(["admin", "promote", "nobody-here"]) == 1


def test_malformed_bodies_are_rejected_not_crashed_and_never_echoed(secured):
    c = client(secured)
    for body in (b'{"username": "x", "password": NaN}', b'{"password": 1e999}', bytes([0xff, 0xfe]), b"{oops"):
        for ct in ("application/json", "text/plain"):
            r = c.post("/api/auth/login", content=body, headers={"Content-Type": ct})
            assert r.status_code in (400, 422), (body, ct, r.status_code)
    r = c.post("/api/auth/login", json={"username": "someone", "password": ["my-secret-pass"]})
    assert r.status_code == 422 and "my-secret-pass" not in r.text  # the submitted value is not repeated


def test_simultaneous_sign_ups_for_one_name_give_one_account_and_no_errors(secured):
    import threading

    name, codes = "race" + uuid.uuid4().hex[:5], []
    def go():
        codes.append(client(secured).post("/api/auth/signup", json={"username": name, "password": "race pass 123"}).status_code)
    ts = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(codes) == [200] + [400] * 5


def test_database_schema_is_versioned():
    assert store.schema_version() == store.SCHEMA_VERSION
