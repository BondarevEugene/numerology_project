"""Closed pilot access: operator-issued random keys, separately revocable browser sessions."""

import re
import sqlite3
import time
from contextlib import closing
from contextvars import ContextVar
from dataclasses import dataclass
from hmac import compare_digest
from html import escape
from secrets import token_urlsafe
from urllib.parse import parse_qs, urlsplit

from .i18n import tr
from .progress import AccountProfile, COOKIE, TOKEN, _key, cookie_token

SESSION_AGE = 14 * 86400
LOGIN = re.compile(r"[a-z0-9][a-z0-9_.-]{2,39}")
PROGRESS_TABLES = ("snapshot", "practice_attempt", "route_choice")
_request_state = ContextVar("genos_account_state", default="")


def signed_in():
    return _request_state.get() == "signed-in"


def navigation():
    state = _request_state.get()
    if not state:
        return ""
    return f'<a class="account-nav" href="/account">{tr("Мой аккаунт" if signed_in() else "Войти")}</a>'


def _login(value):
    value = value.strip().lower()
    if not LOGIN.fullmatch(value):
        raise ValueError("Login must have 3–40 letters, digits, or ._-")
    return value


@dataclass(frozen=True)
class Identity:
    login: str
    profile: AccountProfile


class Accounts:
    def __init__(self, progress, origin):
        # Only allow cleartext HTTP for an explicit local test address.
        parsed = urlsplit(origin)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment
                or (parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"})
                or origin != f"{parsed.scheme}://{parsed.netloc}"):
            raise ValueError("Use an HTTPS site origin without a path (or HTTP loopback for local testing)")
        self.origin = origin
        self.secure = parsed.scheme == "https"
        self.cookie_name = "__Host-genos_session" if self.secure else "genos_session"
        self.path = progress.path
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS pilot_account (
                    login TEXT PRIMARY KEY,
                    profile TEXT NOT NULL UNIQUE,
                    access_digest TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pilot_session (
                    digest TEXT PRIMARY KEY,
                    login TEXT NOT NULL,
                    expires INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS pilot_session_login ON pilot_session(login);
            """)

    def issue(self, login, *, replace=False):
        login = _login(login)
        key = token_urlsafe(32)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if replace:
                updated = db.execute("UPDATE pilot_account SET access_digest=? WHERE login=?", (_key(key), login))
                if updated.rowcount != 1:
                    raise ValueError("Account does not exist")
                db.execute("DELETE FROM pilot_session WHERE login=?", (login,))
            else:
                try:
                    db.execute("INSERT INTO pilot_account VALUES(?,?,?)",
                               (login, _key(token_urlsafe(32)), _key(key)))
                except sqlite3.IntegrityError as exc:
                    raise ValueError("Login already exists; use explicit key rotation") from exc
        return key

    def bootstrap_digest(self, login, digest):
        """Create a pilot account once; a restart never restores a rotated/revoked key."""
        login = _login(login)
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid pilot access digest")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR IGNORE INTO pilot_account VALUES(?,?,?)",
                       (login, _key(token_urlsafe(32)), digest))

    def revoke(self, login):
        login = _login(login)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            # Rotate to an undisclosed key and invalidate all active sessions.
            updated = db.execute("UPDATE pilot_account SET access_digest=? WHERE login=?",
                                 (_key(token_urlsafe(32)), login))
            if updated.rowcount != 1:
                raise ValueError("Account does not exist")
            db.execute("DELETE FROM pilot_session WHERE login=?", (login,))

    def cookie(self, token="", age=0, *, name=None):
        secure = "; Secure" if self.secure else ""
        return f"{name or self.cookie_name}={token}; Path=/; Max-Age={age}; HttpOnly; SameSite=Strict{secure}"

    def sign_in(self, login, key, *, migrate=None):
        try:
            login = _login(login)
        except ValueError:
            return None, False
        if not TOKEN.fullmatch(key):
            return None, False
        digest = _key(key)
        now = int(time.time())
        token = token_urlsafe(32)
        with closing(sqlite3.connect(self.path)) as db, db:
            # Verify before locking for a write, and pin the verified key in
            # the write transaction so a concurrent rotation cannot be undone.
            row = db.execute("SELECT profile, access_digest FROM pilot_account WHERE login=?", (login,)).fetchone()
            if not compare_digest(digest, row[1] if row else "0" * 64) or row is None:
                return None, False
            profile, _ = row
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM pilot_account WHERE login=? AND access_digest=?",
                              (login, digest)).fetchone():
                return None, False
            if migrate:
                guest_key = _key(migrate)
                # Move only into an empty account. Never overwrite or merge timelines.
                if _has_data(db, guest_key):
                    if _has_data(db, profile):
                        return None, True
                    for table in PROGRESS_TABLES:
                        db.execute(f"UPDATE {table} SET profile=? WHERE profile=?", (profile, guest_key))
            db.execute("DELETE FROM pilot_session WHERE expires<=?", (now,))
            db.execute("INSERT INTO pilot_session VALUES(?,?,?)", (_key(token), login, now + SESSION_AGE))
        return token, False

    def identity(self, environ):
        token = cookie_token(environ, self.cookie_name)
        if not token:
            return None
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT a.login, a.profile FROM pilot_session s JOIN pilot_account a USING(login)"
                " WHERE s.digest=? AND s.expires>?", (_key(token), int(time.time())),
            ).fetchone()
        return Identity(row[0], AccountProfile(row[1])) if row else None

    def sign_out(self, environ):
        token = cookie_token(environ, self.cookie_name)
        if token:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("DELETE FROM pilot_session WHERE digest=?", (_key(token),))

    def wrap(self, app):
        def wrapped(environ, start_response):
            identity = self.identity(environ)
            environ["genos.account_identity"] = identity
            state = _request_state.set("signed-in" if identity else "guest")
            try:
                def headers(status, values):
                    filtered = [
                        (name, value + "; Secure" if self.secure and name == "Set-Cookie"
                         and "; Secure" not in value else value) for name, value in values
                    ]
                    return start_response(status, filtered + [
                        ("Referrer-Policy", "same-origin"),
                        ("X-Frame-Options", "DENY"),
                        ("X-Content-Type-Options", "nosniff"),
                        ("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; img-src 'self' data:; "
                         "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"),
                    ])
                return app(environ, headers)
            finally:
                _request_state.reset(state)
        return wrapped


def _has_data(db, profile):
    for table in PROGRESS_TABLES:
        extra = " AND route_key <> 'account-last-route'" if table == "route_choice" else ""
        if db.execute(f"SELECT 1 FROM {table} WHERE profile=?{extra} LIMIT 1", (profile,)).fetchone():
            return True
    return False


def read_form(environ):
    length = int(environ.get("CONTENT_LENGTH") or 0)
    if not 0 < length <= 2048 or environ.get("CONTENT_TYPE", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise ValueError("Invalid account form")
    return parse_qs(environ["wsgi.input"].read(length).decode("utf-8"), max_num_fields=4)


def sign_in_form(has_guest, error="", *, closed=False, action="/account"):
    move = (
        f'<label class="account-move"><input type="checkbox" name="move" value="1">'
        f'{tr("Перенести прогресс из этого браузера")}</label>'
        f'<p class="muted">{tr("Перенос доступен, только если в аккаунте ещё нет прогресса.")}</p>'
        if has_guest else ""
    )
    notice = f'<p class="error" role="alert">{tr(error)}</p>' if error else ""
    return (
        '<section class="panel account-panel"><p class="eyebrow">GEN–OS</p>'
        f'<h1>{tr("Войти в GEN-OS")}</h1><p>{tr("Введи логин и ключ доступа, выданные для пилота.")}</p>{notice}'
        f'<form class="account-form" method="post" action="{escape(action, quote=True)}">'
        f'<label>{tr("Логин")}<input name="login" autocomplete="username" autocapitalize="none" maxlength="40" required></label>'
        f'<label>{tr("Ключ доступа")}<input type="password" name="key" autocomplete="current-password" maxlength="43" required></label>'
        f'{move}<button>{tr("Войти")}</button></form>'
        + ("" if closed else f'<p><a href="/transfer">{tr("Продолжить без входа")}</a></p>')
        + '</section>'
    )
