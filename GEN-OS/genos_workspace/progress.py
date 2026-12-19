"""Private, browser-local self-assessment snapshots for the GEN-OS prototype."""

import json
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from secrets import token_urlsafe

COOKIE = "genos_local_profile"
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")


@dataclass(frozen=True)
class Snapshot:
    role: str
    date: str
    skills: tuple[str, ...]


def browser_token(environ):
    try:
        entry = SimpleCookie(environ.get("HTTP_COOKIE", "")).get(COOKIE)
    except CookieError:
        return None
    return entry.value if entry and TOKEN.fullmatch(entry.value) else None


def profile_cookie(token):
    return f"{COOKIE}={token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict"


def _key(token):
    return sha256(token.encode("ascii")).hexdigest()


class ProgressStore:
    """Append-only history, sorted by insert order even within the same second."""

    def __init__(self, path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS snapshot (
                    id INTEGER PRIMARY KEY,
                    profile TEXT NOT NULL,
                    role TEXT NOT NULL,
                    created TEXT NOT NULL,
                    skills TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS snapshot_lookup
                ON snapshot(profile, role, id);
            """)

    def history(self, token, role=None):
        if not token:
            return ()
        query = "SELECT role, created, skills FROM snapshot WHERE profile = ?"
        params = (_key(token),)
        if role is not None:
            query += " AND role = ?"
            params += (role,)
        with closing(sqlite3.connect(self.path)) as db:
            return tuple(
                Snapshot(code, created, tuple(json.loads(picks)))
                for code, created, picks in db.execute(query + " ORDER BY id", params)
            )

    def save(self, token, role, skills):
        encoded = json.dumps(sorted(set(skills)), ensure_ascii=False, separators=(",", ":"))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            profile = _key(token) if token else None
            exists = profile and db.execute(
                "SELECT 1 FROM snapshot WHERE profile = ? LIMIT 1", (profile,)
            ).fetchone()
            if not exists:
                token = token_urlsafe(32)
                profile = _key(token)
            previous = db.execute(
                "SELECT skills FROM snapshot WHERE profile = ? AND role = ? ORDER BY id DESC LIMIT 1",
                (profile, role),
            ).fetchone()
            if not previous or previous[0] != encoded:
                db.execute(
                    "INSERT INTO snapshot(profile,role,created,skills) VALUES(?,?,?,?)",
                    (profile, role, datetime.now(UTC).isoformat(timespec="seconds"), encoded),
                )
        return token
