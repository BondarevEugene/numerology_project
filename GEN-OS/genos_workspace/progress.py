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
class AccountProfile:
    """Internal identity obtained from a verified account session, never from a form."""

    key: str


@dataclass(frozen=True)
class Snapshot:
    role: str
    date: str
    skills: tuple[str, ...]


@dataclass(frozen=True)
class Attempt:
    id: int
    case: str
    date: str
    answers: tuple[str, ...]


def cookie_token(environ, name):
    try:
        entry = SimpleCookie(environ.get("HTTP_COOKIE", "")).get(name)
    except CookieError:
        return None
    return entry.value if entry and TOKEN.fullmatch(entry.value) else None


def browser_token(environ):
    return cookie_token(environ, COOKIE)


def profile_cookie(token):
    return f"{COOKIE}={token}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict"


def _key(token):
    return token.key if isinstance(token, AccountProfile) else sha256(token.encode("ascii")).hexdigest()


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
                CREATE TABLE IF NOT EXISTS practice_attempt (
                    id INTEGER PRIMARY KEY,
                    profile TEXT NOT NULL,
                    case_key TEXT NOT NULL,
                    created TEXT NOT NULL,
                    answers TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS route_choice (
                    profile TEXT NOT NULL,
                    route_key TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    PRIMARY KEY (profile, route_key)
                );
                CREATE INDEX IF NOT EXISTS practice_lookup
                ON practice_attempt(profile, case_key, id);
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

    def attempts(self, token, case=None):
        if not token:
            return ()
        query = "SELECT id, case_key, created, answers FROM practice_attempt WHERE profile = ?"
        params = (_key(token),)
        if case is not None:
            query += " AND case_key = ?"
            params += (case,)
        with closing(sqlite3.connect(self.path)) as db:
            return tuple(
                Attempt(attempt_id, key, created, tuple(json.loads(answers)))
                for attempt_id, key, created, answers in db.execute(query + " ORDER BY id", params)
            )

    def route_choice(self, token, route):
        if not token:
            return None
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT direction FROM route_choice WHERE profile=? AND route_key=?",
                             (_key(token), route)).fetchone()
        return row[0] if row else None

    def save_route_choice(self, token, route, direction):
        return self.save_route_choices(token, {route: direction})

    def save_route_choices(self, token, choices):
        # The route handler has verified its own access rules.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            token, profile = self._profile_for_write(db, token)
            db.executemany(
                "INSERT INTO route_choice VALUES(?,?,?) ON CONFLICT(profile,route_key) "
                "DO UPDATE SET direction=excluded.direction",
                ((profile, route, direction) for route, direction in choices.items()),
            )
        return token

    def prefixed_choices(self, token, prefix):
        if not token:
            return {}
        with closing(sqlite3.connect(self.path)) as db:
            return {route[len(prefix):]: direction for route, direction in db.execute(
                "SELECT route_key,direction FROM route_choice WHERE profile=? AND route_key GLOB ?",
                (_key(token), prefix + "*"),
            )}

    def save_badge_once(self, token, case, evidence):
        """Append one award per profile and versioned exercise, even on concurrent submits."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            token, profile = self._profile_for_write(db, token)
            if not db.execute(
                "SELECT 1 FROM practice_attempt WHERE profile=? AND case_key=? LIMIT 1", (profile, case),
            ).fetchone():
                db.execute("INSERT INTO practice_attempt(profile,case_key,created,answers) VALUES(?,?,?,?)",
                           (profile, case, datetime.now(UTC).isoformat(timespec="seconds"), json.dumps([evidence])))
        return token

    @staticmethod
    def _profile_for_write(db, token):
        if isinstance(token, AccountProfile):
            return token, token.key
        profile = _key(token) if token else None
        exists = profile and db.execute(
            "SELECT 1 FROM snapshot WHERE profile = ? "
            "UNION ALL SELECT 1 FROM practice_attempt WHERE profile = ? "
            "UNION ALL SELECT 1 FROM route_choice WHERE profile = ? LIMIT 1",
            (profile, profile, profile),
        ).fetchone()
        if not exists:
            token = token_urlsafe(32)
            profile = _key(token)
        return token, profile

    def save_attempt(self, token, case, answers):
        encoded = json.dumps(answers, ensure_ascii=False, separators=(",", ":"))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            token, profile = self._profile_for_write(db, token)
            previous = db.execute(
                "SELECT answers FROM practice_attempt WHERE profile = ? AND case_key = ? "
                "ORDER BY id DESC LIMIT 1",
                (profile, case),
            ).fetchone()
            if not previous or previous[0] != encoded:
                db.execute(
                    "INSERT INTO practice_attempt(profile,case_key,created,answers) VALUES(?,?,?,?)",
                    (profile, case, datetime.now(UTC).isoformat(timespec="seconds"), encoded),
                )
        return token

    def save(self, token, role, skills):
        encoded = json.dumps(sorted(set(skills)), ensure_ascii=False, separators=(",", ":"))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            token, profile = self._profile_for_write(db, token)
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
