"""SQLite persistence (standard library only): users, sign-in tokens, conversations,
messages, hash-chained audit records and reply feedback.

SQLite is a full SQL database in a single file, so the app needs no separate
database server. The schema is versioned and migrated in place; the database runs
in write-ahead-log mode with foreign keys on, so deleting a user or a conversation
removes everything that belongs to it.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

_LOCK = threading.RLock()
_READY: set = set()  # database files whose schema is up to date in this process
SCHEMA_VERSION = 4  # 4: users.role

_SCHEMA = """
CREATE TABLE IF NOT EXISTS _meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL DEFAULT '',
    pw_hash TEXT NOT NULL,
    created REAL NOT NULL,
    last_login REAL
);
CREATE TABLE IF NOT EXISTS auth_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created REAL NOT NULL, expires REAL NOT NULL, last_seen REAL NOT NULL,
    agent TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, domain TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL,
    title TEXT NOT NULL DEFAULT '', state TEXT NOT NULL, stack TEXT NOT NULL DEFAULT '[]',
    settings TEXT NOT NULL DEFAULT '{}', otp_failures INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS messages (
    session_id TEXT NOT NULL, idx INTEGER NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL,
    hidden INTEGER NOT NULL DEFAULT 0, meta TEXT NOT NULL DEFAULT '{}', ts REAL NOT NULL,
    PRIMARY KEY (session_id, idx)
);
CREATE TABLE IF NOT EXISTS audit (
    session_id TEXT NOT NULL, idx INTEGER NOT NULL, record TEXT NOT NULL,
    PRIMARY KEY (session_id, idx)
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL, msg_idx INTEGER NOT NULL, user_id INTEGER,
    rating INTEGER NOT NULL, note TEXT NOT NULL DEFAULT '', reply TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '', ts REAL NOT NULL,
    UNIQUE (session_id, msg_idx)
);
"""


def _db_path() -> Path:
    base = Path(os.environ.get("CONVGUARD_DATA", Path.cwd() / "data"))
    return Path(os.environ.get("CONVGUARD_DB", base / "convguard.db"))


def _migrate(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(sessions)").fetchall()}
    for col, ddl in (("host_token", "TEXT"), ("user_id", "INTEGER"), ("custom_title", "TEXT NOT NULL DEFAULT ''"),
                     ("pinned", "INTEGER NOT NULL DEFAULT 0")):
        if col not in cols:  # additive migrations for databases made by older versions
            conn.execute(f"ALTER TABLE sessions ADD COLUMN {col} {ddl}")
    ucols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    if "role" not in ucols:
        conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id, pinned, updated);
        CREATE INDEX IF NOT EXISTS ix_tokens_user ON auth_tokens(user_id);
        CREATE INDEX IF NOT EXISTS ix_feedback_user ON feedback(user_id, ts);
        """
    )
    conn.execute("INSERT OR REPLACE INTO _meta(k, v) VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
    conn.commit()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    key = str(path.resolve())
    if key not in _READY:
        conn.execute("PRAGMA journal_mode = WAL")  # readers never wait for the writer
        _migrate(conn)
        _READY.add(key)
    return conn


class _Tx:
    """``with _Tx() as conn:`` one locked connection, committed on success."""

    def __enter__(self) -> sqlite3.Connection:
        _LOCK.acquire()
        try:
            self.conn = _connect()
        except Exception:
            _LOCK.release()
            raise
        return self.conn

    def __exit__(self, exc_type, *_):
        try:
            if exc_type is None:
                self.conn.commit()
            self.conn.close()
        finally:
            _LOCK.release()


def schema_version() -> int:
    with _Tx() as conn:
        row = conn.execute("SELECT v FROM _meta WHERE k='schema_version'").fetchone()
        return int(row["v"]) if row else 0


# ---- users and sign-in tokens -------------------------------------------------------------
def create_user(username: str, name: str, pw_hash: str, role: str = "user") -> int:
    with _Tx() as conn:
        cur = conn.execute("INSERT INTO users(username, name, pw_hash, created, role) VALUES(?,?,?,?,?)",
                           (username, name, pw_hash, time.time(), role))
        return int(cur.lastrowid)


def set_role(user_id: int, role: str) -> None:
    with _Tx() as conn:
        conn.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))


def count_admins() -> int:
    with _Tx() as conn:
        return conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]


def list_users() -> List[Dict[str, Any]]:
    with _Tx() as conn:
        rows = conn.execute(
            """SELECT u.id, u.username, u.name, u.role, u.created, u.last_login,
                      (SELECT COUNT(*) FROM sessions s WHERE s.user_id = u.id) AS conversations,
                      (SELECT COUNT(*) FROM feedback f WHERE f.user_id = u.id) AS feedback
               FROM users u ORDER BY u.role = 'admin' DESC, u.created""").fetchall()
        return [dict(r) for r in rows]


def user_by_name(username: str) -> Optional[Dict[str, Any]]:
    with _Tx() as conn:
        r = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        return dict(r) if r else None


def user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    with _Tx() as conn:
        r = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return dict(r) if r else None


def set_password(user_id: int, pw_hash: str) -> None:
    with _Tx() as conn:
        conn.execute("UPDATE users SET pw_hash=? WHERE id=?", (pw_hash, user_id))


def set_name(user_id: int, name: str) -> None:
    with _Tx() as conn:
        conn.execute("UPDATE users SET name=? WHERE id=?", (name, user_id))


def touch_login(user_id: int) -> None:
    with _Tx() as conn:
        conn.execute("UPDATE users SET last_login=? WHERE id=?", (time.time(), user_id))


def delete_user(user_id: int) -> None:
    """Remove the user and everything they own."""
    with _Tx() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM sessions WHERE user_id=?", (user_id,))]
        for sid in ids:
            _delete_session(conn, sid)
        conn.execute("DELETE FROM feedback WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))  # tokens cascade


def add_token(token_hash: str, user_id: int, ttl: float, agent: str = "") -> None:
    now = time.time()
    with _Tx() as conn:
        conn.execute("DELETE FROM auth_tokens WHERE expires < ?", (now,))  # housekeeping
        conn.execute("INSERT INTO auth_tokens(token_hash, user_id, created, expires, last_seen, agent) VALUES(?,?,?,?,?,?)",
                     (token_hash, user_id, now, now + ttl, now, agent[:200]))


def user_for_token(token_hash: str) -> Optional[Dict[str, Any]]:
    now = time.time()
    with _Tx() as conn:
        r = conn.execute(
            """SELECT u.id, u.username, u.name, u.role, u.created, t.expires, t.last_seen FROM auth_tokens t
               JOIN users u ON u.id = t.user_id WHERE t.token_hash=? AND t.expires > ?""",
            (token_hash, now)).fetchone()
        if not r:
            return None
        if now - r["last_seen"] > 60:  # do not write on every request
            conn.execute("UPDATE auth_tokens SET last_seen=? WHERE token_hash=?", (now, token_hash))
        return dict(r)


def delete_token(token_hash: str) -> None:
    with _Tx() as conn:
        conn.execute("DELETE FROM auth_tokens WHERE token_hash=?", (token_hash,))


def delete_tokens(user_id: int, keep: Optional[str] = None) -> int:
    with _Tx() as conn:
        cur = conn.execute("DELETE FROM auth_tokens WHERE user_id=? AND token_hash != ?", (user_id, keep or ""))
        return cur.rowcount


def count_tokens(user_id: int) -> int:
    with _Tx() as conn:
        return conn.execute("SELECT COUNT(*) FROM auth_tokens WHERE user_id=? AND expires > ?",
                            (user_id, time.time())).fetchone()[0]


# ---- conversations ------------------------------------------------------------------------
def save_session(session) -> None:
    """Upsert a session, its messages and any audit records not yet stored."""
    with _Tx() as conn:
        first_user = next((m["content"] for m in session.history
                           if m["role"] == "user" and not m.get("hidden")), "")
        now = time.time()
        conn.execute(
            """INSERT INTO sessions(id, domain, created, updated, title, state, stack, settings, otp_failures,
                                    host_token, user_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET updated=excluded.updated, title=excluded.title,
                 state=excluded.state, stack=excluded.stack, settings=excluded.settings,
                 otp_failures=excluded.otp_failures, host_token=excluded.host_token""",
            (session.id, session.domain.id, getattr(session, "created", now), now, first_user[:80],
             session.guard.state, json.dumps(session.guard.stack),
             json.dumps({**session.settings(), "_host": session.host_state()}), session.otp_failures,
             session.host_token, getattr(session, "user_id", None)),
        )
        conn.execute("DELETE FROM messages WHERE session_id=?", (session.id,))
        conn.executemany(
            "INSERT INTO messages(session_id, idx, role, content, hidden, meta, ts) VALUES(?,?,?,?,?,?,?)",
            [(session.id, i, m["role"], m["content"], 1 if m.get("hidden") else 0,
              json.dumps(m.get("meta", {}), default=str), m.get("ts", now))
             for i, m in enumerate(session.history)],
        )
        have = conn.execute("SELECT COUNT(*) FROM audit WHERE session_id=?", (session.id,)).fetchone()[0]
        records = session.guard.export()
        conn.executemany(
            "INSERT OR REPLACE INTO audit(session_id, idx, record) VALUES(?,?,?)",
            [(session.id, i, json.dumps(r, default=str)) for i, r in enumerate(records) if i >= have],
        )


def list_sessions(limit: int = 50, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """Pinned first, then most recently updated. ``user_id`` None lists every conversation (auth off)."""
    where, args = ("WHERE s.user_id=?", [user_id]) if user_id is not None else ("", [])
    with _Tx() as conn:
        rows = conn.execute(
            f"""SELECT s.id, s.domain, s.created, s.updated, s.state, s.pinned,
                       COALESCE(NULLIF(s.custom_title, ''), s.title) AS title,
                       (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id AND m.hidden = 0
                                                         AND m.role='user') AS turns,
                       (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id AND m.hidden = 0
                                                         AND m.idx > 0) AS messages
                FROM sessions s {where} ORDER BY s.pinned DESC, s.updated DESC LIMIT ?""",
            (*args, limit)).fetchall()
        return [dict(r) for r in rows]


def session_owner(session_id: str) -> Optional[int]:
    with _Tx() as conn:
        r = conn.execute("SELECT user_id FROM sessions WHERE id=?", (session_id,)).fetchone()
        return r["user_id"] if r else None


def update_session_meta(session_id: str, title: Optional[str] = None, pinned: Optional[bool] = None) -> None:
    with _Tx() as conn:
        if title is not None:
            conn.execute("UPDATE sessions SET custom_title=? WHERE id=?", (title, session_id))
        if pinned is not None:
            conn.execute("UPDATE sessions SET pinned=? WHERE id=?", (1 if pinned else 0, session_id))


def load_session(session_id: str) -> Optional[Dict[str, Any]]:
    with _Tx() as conn:
        s = conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
        if not s:
            return None
        msgs = conn.execute(
            "SELECT role, content, hidden, meta, ts FROM messages WHERE session_id=? ORDER BY idx",
            (session_id,)).fetchall()
        audit = conn.execute(
            "SELECT record FROM audit WHERE session_id=? ORDER BY idx", (session_id,)).fetchall()
        return {
            "session": dict(s),
            "messages": [{"role": m["role"], "content": m["content"], "hidden": bool(m["hidden"]),
                          "meta": json.loads(m["meta"]), "ts": m["ts"]} for m in msgs],
            "audit": [json.loads(a["record"]) for a in audit],
        }


def _delete_session(conn: sqlite3.Connection, session_id: str) -> None:
    for table, col in (("messages", "session_id"), ("audit", "session_id"), ("feedback", "session_id"),
                       ("sessions", "id")):
        conn.execute(f"DELETE FROM {table} WHERE {col}=?", (session_id,))


def delete_session(session_id: str) -> bool:
    with _Tx() as conn:
        _delete_session(conn, session_id)
        return True


# ---- feedback on replies ----------------------------------------------------------------------
def save_feedback(session_id: str, msg_idx: int, user_id: Optional[int], rating: int, note: str,
                  reply: str, source: str) -> None:
    with _Tx() as conn:
        conn.execute(
            """INSERT INTO feedback(session_id, msg_idx, user_id, rating, note, reply, source, ts)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(session_id, msg_idx) DO UPDATE SET rating=excluded.rating, note=excluded.note,
                 ts=excluded.ts""",
            (session_id, msg_idx, user_id, rating, note, reply, source, time.time()))


def clear_feedback(session_id: str, msg_idx: int) -> None:
    with _Tx() as conn:
        conn.execute("DELETE FROM feedback WHERE session_id=? AND msg_idx=?", (session_id, msg_idx))


def feedback_for_session(session_id: str) -> Dict[int, int]:
    with _Tx() as conn:
        return {r["msg_idx"]: r["rating"] for r in
                conn.execute("SELECT msg_idx, rating FROM feedback WHERE session_id=?", (session_id,))}


def list_feedback(user_id: Optional[int] = None, limit: int = 200) -> List[Dict[str, Any]]:
    where, args = ("WHERE f.user_id=?", [user_id]) if user_id is not None else ("", [])
    with _Tx() as conn:
        rows = conn.execute(
            f"""SELECT f.session_id, f.msg_idx, f.rating, f.note, f.reply, f.source, f.ts, s.domain,
                       u.username
                FROM feedback f LEFT JOIN sessions s ON s.id = f.session_id
                LEFT JOIN users u ON u.id = f.user_id {where}
                ORDER BY f.ts DESC LIMIT ?""", (*args, limit)).fetchall()
        return [dict(r) for r in rows]


def export_user(user_id: int) -> Dict[str, Any]:
    """Everything stored about one user, for the "download my data" button."""
    user = user_by_id(user_id) or {}
    user.pop("pw_hash", None)
    convs = []
    for meta in list_sessions(10_000, user_id):
        data = load_session(meta["id"]) or {}
        convs.append({**meta, "messages": [m for m in data.get("messages", []) if not m["hidden"]]})
    return {"user": user, "conversations": convs, "feedback": list_feedback(user_id, 10_000),
            "exported": time.time()}
