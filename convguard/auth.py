"""Accounts for the ConvGuard app itself (standard library only).

* Passwords are hashed with scrypt (memory-hard) and a random salt per user.
* A sign-in creates a random token that lives only in an HttpOnly, SameSite=Strict
  cookie; the database keeps just its SHA-256, so a stolen database cannot be used
  to sign in.
* Repeated wrong passwords for a name or from an address are slowed down.

This is separate from the banking demo's one-time password, which is the *host
application's* check on the bank customer inside a conversation.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from typing import Dict, Optional

from convguard import store

COOKIE = "cg_auth"
TOKEN_TTL = 30 * 24 * 3600  # 30 days
_N, _R, _P = 2 ** 14, 8, 1

USERNAME_RE = re.compile(r"[a-z0-9][a-z0-9_.-]{2,31}")
MIN_PASSWORD = 8


class AuthError(ValueError):
    pass


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(base64.b64decode(dk)))
        return hmac.compare_digest(got, base64.b64decode(dk))
    except Exception:
        return False


_DUMMY = hash_password("timing-equaliser")  # unknown names cost the same time as wrong passwords


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def check_new_password(password: str, username: str = "") -> None:
    if len(password) < MIN_PASSWORD:
        raise AuthError(f"Use at least {MIN_PASSWORD} characters for the password.")
    if len(password) > 200:
        raise AuthError("That password is too long.")
    if username and password.lower() == username.lower():
        raise AuthError("The password can't be the same as the username.")
    if password.lower() in {"password", "password1", "12345678", "123456789", "qwertyui", "iloveyou"}:
        raise AuthError("That password is too common. Choose another.")


def normalise_username(username: str) -> str:
    u = (username or "").strip().lower()
    if not USERNAME_RE.fullmatch(u):
        raise AuthError("Usernames are 3 to 32 characters: letters, numbers, dot, dash or underscore.")
    return u


# ---- throttling of failed sign-ins ------------------------------------------------------------
_FAILS: Dict[str, deque] = defaultdict(deque)
_FAILS_LOCK = threading.Lock()
WINDOW = 300
MAX_FAILS = {"u": 5, "ip": 30}  # strict per account; looser per address, which many people may share


def _throttled(*keys: str) -> Optional[int]:
    now = time.time()
    with _FAILS_LOCK:
        for k in keys:
            q = _FAILS[k]
            while q and now - q[0] > WINDOW:
                q.popleft()
            if len(q) >= MAX_FAILS[k.split(":", 1)[0]]:
                return int(WINDOW - (now - q[0])) + 1
    return None


def _fail(*keys: str) -> None:
    with _FAILS_LOCK:
        for k in keys:
            _FAILS[k].append(time.time())


def _clear(*keys: str) -> None:
    with _FAILS_LOCK:
        for k in keys:
            _FAILS.pop(k, None)


# ---- public API ---------------------------------------------------------------------------------
ROLES = ("user", "admin")


def public(user: dict) -> dict:
    return {"id": user["id"], "username": user["username"], "name": user.get("name") or user["username"],
            "created": user.get("created"), "role": user.get("role") or "user"}


def is_admin(user: Optional[dict]) -> bool:
    return bool(user) and user.get("role") == "admin"


def ensure_admin(data_dir) -> Optional[str]:
    """Make sure one admin account exists; returns where its credentials were written, if created.

    Uses CONVGUARD_ADMIN_USER / CONVGUARD_ADMIN_PASSWORD when set. Otherwise the account is
    "admin" with a random password, written once to <data>/admin-credentials.txt (readable on
    the server only) so no password ever lives in the source code. Change it after signing in.
    """
    import os
    from pathlib import Path

    if store.count_admins():
        return None
    username = normalise_username(os.environ.get("CONVGUARD_ADMIN_USER", "admin"))
    password = os.environ.get("CONVGUARD_ADMIN_PASSWORD") or secrets.token_urlsafe(12)
    existing = store.user_by_name(username)
    if existing:  # an ordinary account already has the name: promote it, keep its password
        store.set_role(existing["id"], "admin")
        return None
    check_new_password(password, username)
    store.create_user(username, "Administrator", hash_password(password), role="admin")
    if os.environ.get("CONVGUARD_ADMIN_PASSWORD"):
        return None  # the operator chose it, so it is not written anywhere
    path = Path(data_dir) / "admin-credentials.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "ConvGuard admin account (created automatically on first start)\n"
        f"username: {username}\npassword: {password}\n\n"
        "Sign in, change this password under Account, then delete this file.\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return str(path)


def set_role(actor: dict, user_id: int, role: str) -> dict:
    if role not in ROLES:
        raise AuthError("Role must be user or admin.")
    target = store.user_by_id(user_id)
    if not target:
        raise AuthError("No such user.")
    if target.get("role") == "admin" and role != "admin" and store.count_admins() <= 1:
        raise AuthError("There must always be at least one admin.")
    store.set_role(user_id, role)
    return public({**target, "role": role})


def sign_up(username: str, password: str, name: str = "") -> dict:
    username = normalise_username(username)
    check_new_password(password, username)
    name = re.sub(r"\s+", " ", (name or "").strip())[:60] or username
    if store.user_by_name(username):
        raise AuthError("That username is taken.")
    try:
        uid = store.create_user(username, name, hash_password(password))
    except sqlite3.IntegrityError:  # someone took the name between the check and the insert
        raise AuthError("That username is taken.")
    return public(store.user_by_id(uid))


def sign_in(username: str, password: str, client: str = "?") -> dict:
    u = (username or "").strip().lower()
    wait = _throttled(f"u:{u}", f"ip:{client}")
    if wait:
        raise AuthError(f"Too many attempts. Try again in {wait} seconds.")
    user = store.user_by_name(u) if u else None
    ok = verify_password(password or "", user["pw_hash"] if user else _DUMMY)
    if not user or not ok:
        _fail(f"u:{u}", f"ip:{client}")
        raise AuthError("That username and password don't match.")
    _clear(f"u:{u}")
    store.touch_login(user["id"])
    return public(user)


def issue_token(user_id: int, agent: str = "") -> str:
    token = secrets.token_urlsafe(32)
    store.add_token(_token_hash(token), user_id, TOKEN_TTL, agent)
    return token


def user_for(token: Optional[str]) -> Optional[dict]:
    if not token or len(token) > 200:
        return None
    u = store.user_for_token(_token_hash(token))
    return public(u) if u else None


def sign_out(token: Optional[str]) -> None:
    if token:
        store.delete_token(_token_hash(token))


def change_password(user_id: int, current: str, new: str, keep_token: Optional[str]) -> int:
    user = store.user_by_id(user_id)
    if not user or not verify_password(current or "", user["pw_hash"]):
        raise AuthError("The current password is wrong.")
    check_new_password(new, user["username"])
    store.set_password(user_id, hash_password(new))
    # every other device is signed out; this one stays signed in
    return store.delete_tokens(user_id, keep=_token_hash(keep_token) if keep_token else None)


def delete_account(user_id: int, password: str) -> None:
    user = store.user_by_id(user_id)
    if not user or not verify_password(password or "", user["pw_hash"]):
        raise AuthError("The password is wrong.")
    if user.get("role") == "admin" and store.count_admins() <= 1:
        raise AuthError("You are the only admin. Make someone else an admin before deleting this account.")
    store.delete_user(user_id)
