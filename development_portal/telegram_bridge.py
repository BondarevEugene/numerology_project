"""Optional portal/Telegram account binding. No birthdays or readings cross this API."""

import hashlib
import hmac
import re
import secrets
import sqlite3
import time

TOKEN = re.compile(r"[A-Za-z0-9_-]{32}")
SCHEMA = """
CREATE TABLE IF NOT EXISTS telegram_link (
 user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
 identity TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS telegram_pair (
 user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
 token_hash TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL,
 identity TEXT, proof TEXT, attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS telegram_ticket (
 user_id INTEGER PRIMARY KEY REFERENCES account(id) ON DELETE CASCADE,
 token_hash TEXT UNIQUE NOT NULL, expires INTEGER NOT NULL
);
"""


def digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def identity(pepper, user):
    if type(user) is not int or not 0 < user < 2**63:
        raise ValueError("identity")
    return hmac.new(
        pepper.encode(), f"telegram:{user}".encode(), hashlib.sha256
    ).hexdigest()


def proof(pepper, token_hash, code):
    return hmac.new(
        pepper.encode(), f"pair:{token_hash}:{code}".encode(), hashlib.sha256
    ).hexdigest()


def begin(db, uid, now=None):
    now = int(time.time()) if now is None else now
    token = secrets.token_urlsafe(24)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM telegram_link WHERE user_id=?", (uid,)).fetchone():
            raise ValueError("already linked")
        db.execute("DELETE FROM telegram_pair WHERE expires<=?", (now,))
        db.execute(
            "INSERT INTO telegram_pair(user_id,token_hash,expires) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET token_hash=excluded.token_hash,"
            "expires=excluded.expires,identity=NULL,proof=NULL,attempts=0",
            (uid, digest(token), now + 300),
        )
    return token


def claim(db, pepper, token, telegram_user, now=None):
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        raise ValueError("token")
    now = int(time.time()) if now is None else now
    ident = identity(pepper, telegram_user)
    token_hash = digest(token)
    code = f"{secrets.randbelow(1000000):06d}"
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM telegram_link WHERE identity=?", (ident,)
        ).fetchone():
            raise ValueError("already linked")
        result = db.execute(
            "UPDATE telegram_pair SET identity=?,proof=? "
            "WHERE token_hash=? AND expires>? AND identity IS NULL",
            (ident, proof(pepper, token_hash, code), token_hash, now),
        )
        if not result.rowcount:
            raise ValueError("expired or used")
    return code


def confirm(db, pepper, uid, code, now=None):
    now = int(time.time()) if now is None else now
    if not isinstance(code, str) or not re.fullmatch(r"[0-9]{6}", code):
        return False
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT token_hash,identity,proof,attempts FROM telegram_pair "
            "WHERE user_id=? AND expires>? AND identity IS NOT NULL",
            (uid, now),
        ).fetchone()
        if row is None or row[3] >= 5:
            return False
        if not hmac.compare_digest(row[2], proof(pepper, row[0], code)):
            db.execute(
                "UPDATE telegram_pair SET attempts=attempts+1 WHERE user_id=?", (uid,)
            )
            return False
        try:
            db.execute(
                "INSERT INTO telegram_link(user_id,identity) VALUES(?,?)", (uid, row[1])
            )
        except sqlite3.IntegrityError:
            return False
        db.execute("DELETE FROM telegram_pair WHERE user_id=?", (uid,))
    return True


def revoke(db, uid):
    with db:
        db.execute("BEGIN IMMEDIATE")
        for table in ("telegram_link", "telegram_pair", "telegram_ticket"):
            db.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))


def issue(db, pepper, telegram_user, now=None):
    ident = identity(pepper, telegram_user)
    now = int(time.time()) if now is None else now
    token = secrets.token_urlsafe(24)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT user_id FROM telegram_link WHERE identity=?", (ident,)
        ).fetchone()
        if row is None:
            raise ValueError("not linked")
        db.execute("DELETE FROM telegram_ticket WHERE expires<=?", (now,))
        db.execute(
            "INSERT INTO telegram_ticket(user_id,token_hash,expires) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET token_hash=excluded.token_hash,expires=excluded.expires",
            (row[0], digest(token), now + 90),
        )
    return token


def redeem(db, token, current_uid=None, now=None):
    if not isinstance(token, str) or not TOKEN.fullmatch(token):
        return None
    now = int(time.time()) if now is None else now
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT t.user_id FROM telegram_ticket t JOIN telegram_link l ON l.user_id=t.user_id "
            "WHERE token_hash=? AND expires>?",
            (digest(token), now),
        ).fetchone()
        if row is None or (current_uid is not None and current_uid != row[0]):
            return None
        db.execute("DELETE FROM telegram_ticket WHERE user_id=?", (row[0],))
        return row[0]
