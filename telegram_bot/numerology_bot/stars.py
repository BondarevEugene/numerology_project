"""Private, opt-in Telegram Stars orders. No dates or answers in the payment ledger."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from secrets import token_urlsafe
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientSession, ClientTimeout
from cryptography.fernet import Fernet, InvalidToken

from numerology_bot.explorer import portal_link

CURRENCY = "XTR"
QUOTE_TTL = 20 * 60
RESEND_TTL = 7 * 86400
APPROVED_ARTIFACT_TTL = 7 * 86400
MAX_PDF = 8 * 1024 * 1024
MIN_AMOUNT, MAX_AMOUNT = 1, 10000
PRICING_PATH = "/api/internal/bots/numerologicsbot/pdf-pricing"


@dataclass(frozen=True)
class Quote:
    enabled: bool
    amount: int


def parse_quote(data: object) -> Quote | None:
    if not isinstance(data, dict) or set(data) != {"enabled", "currency", "amount"}:
        return None
    enabled, amount = data.get("enabled"), data.get("amount")
    if type(enabled) is not bool or data.get("currency") != CURRENCY:
        return None
    if type(amount) is not int or not MIN_AMOUNT <= amount <= MAX_AMOUNT:
        return None
    return Quote(enabled, amount)


def pricing_endpoint(raw: str) -> str | None:
    selected = portal_link(raw)
    if not selected:
        return None
    target = urlsplit(selected)
    return selected if target.path == PRICING_PATH and not target.query and not target.fragment else None


@dataclass(frozen=True)
class Settings:
    enabled: bool = False
    url: str | None = None
    token: str = ""
    terms: str | None = None
    support: str | None = None

    @classmethod
    def from_env(cls):
        return cls(
            enabled=os.getenv("NUMEROLOGY_PAYMENTS_ENABLED", "false").strip().lower() == "true",
            url=pricing_endpoint(os.getenv("NUMEROLOGY_PRICING_URL", "")),
            token=os.getenv("NUMEROLOGY_PRICING_TOKEN", "").strip(),
            terms=portal_link(os.getenv("NUMEROLOGY_PAYMENT_TERMS_URL", "")),
            support=portal_link(os.getenv("NUMEROLOGY_PAYMENT_SUPPORT_URL", "")),
        )

    def can_invoice(self) -> bool:
        return bool(self.terms and self.support)


async def read_quote(settings: Settings) -> Quote | None:
    if not settings.enabled:
        return Quote(False, MIN_AMOUNT)
    if not pricing_endpoint(settings.url or "") or not settings.token:
        return None
    if not settings.token.isascii() or any(not 33 <= ord(c) <= 126 for c in settings.token):
        return None
    try:
        async with (
            ClientSession(timeout=ClientTimeout(total=2.5), trust_env=False) as session,
            session.get(
                settings.url, allow_redirects=False,
                headers={"Authorization": "Bearer " + settings.token, "Accept": "application/json"},
            ) as response,
        ):
            if response.status != 200 or response.content_type != "application/json":
                return None
            if response.content_length is not None and response.content_length > 2048:
                return None
            data = bytearray()
            async for chunk in response.content.iter_chunked(1024):
                data.extend(chunk)
                if len(data) > 2048:
                    return None
            return parse_quote(json.loads(data))
    except (ClientError, TimeoutError, ValueError, UnicodeError):
        return None


@dataclass(frozen=True)
class Order:
    id: str
    user: int
    lang: str
    amount: int
    state: str
    expires: int
    terms: str


class Orders:
    def __init__(self, path: Path, key: str, *, clock=time.time):
        if not path.is_absolute() or not path.parent.is_dir():
            raise ValueError("A writable persistent payment directory is required")
        self.path = path
        self.clock = clock
        self.cipher = Fernet(key.encode("ascii"))
        with self._tx() as db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("""
                CREATE TABLE IF NOT EXISTS pdf_order (
                    id TEXT PRIMARY KEY, buyer INTEGER NOT NULL, lang TEXT NOT NULL,
                    visit TEXT NOT NULL, currency TEXT NOT NULL DEFAULT 'XTR' CHECK(currency='XTR'),
                    amount INTEGER NOT NULL CHECK(amount BETWEEN 1 AND 10000),
                    state TEXT NOT NULL CHECK(state IN ('offered','issued','approved','paid','refunded','abandoned')),
                    expires INTEGER NOT NULL, terms TEXT NOT NULL,
                    artifact BLOB, artifact_until INTEGER NOT NULL,
                    issued_at INTEGER, checkout_id TEXT UNIQUE, charge TEXT UNIQUE, paid_at INTEGER, delivered_at INTEGER
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS pdf_order_buyer ON pdf_order(buyer, paid_at)")
        path.chmod(0o600)

    @classmethod
    def from_env(cls):
        raw, key = os.getenv("NUMEROLOGY_PAYMENTS_DB", ""), os.getenv("NUMEROLOGY_PAYMENTS_KEY", "")
        if not raw or not key:
            return None
        target = Path(raw).resolve() if Path(raw).is_absolute() else Path(raw)
        if os.getenv("RAILWAY_ENVIRONMENT_ID"):
            mounted = os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "")
            if not mounted or not target.is_relative_to(Path(mounted).resolve()) or target == Path(mounted).resolve():
                raise ValueError("Payment database must be on the attached Railway volume")
        return cls(target, key)

    @contextmanager
    def _tx(self):
        db = sqlite3.connect(self.path, timeout=2)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _order(row) -> Order:
        return Order(row["id"], row["buyer"], row["lang"], row["amount"], row["state"],
                     row["expires"], row["terms"])

    def get(self, oid: str, user: int) -> Order | None:
        with self._tx() as db:
            row = db.execute("SELECT * FROM pdf_order WHERE id=? AND buyer=?", (oid, user)).fetchone()
            return self._order(row) if row else None

    def offer(self, user: int, visit: str, lang: str, amount: int, terms: str, pdf: bytes) -> Order | None:
        if not pdf.startswith(b"%PDF-") or len(pdf) > MAX_PDF:
            raise ValueError("Invalid PDF")
        now = int(self.clock())
        with self._tx() as db:
            # One concurrent payment per buyer; an approved checkout is never
            # abandoned automatically, since Telegram may already have charged.
            previous = db.execute("""
                SELECT * FROM pdf_order WHERE buyer=? AND (
                    state='approved' OR (state IN ('offered','issued') AND expires>?)
                    OR (state='paid' AND visit=?)
                )
                ORDER BY CASE state WHEN 'approved' THEN 0 WHEN 'paid' THEN 1 ELSE 2 END LIMIT 1
            """, (user, now, visit)).fetchone()
            if previous:
                if previous["state"] == "offered" and (previous["amount"] != amount or previous["terms"] != terms):
                    db.execute("DELETE FROM pdf_order WHERE id=? AND state='offered'", (previous["id"],))
                elif previous["visit"] == visit:
                    return self._order(previous)
                else:
                    return None
            oid = token_urlsafe(18)
            db.execute("""
                INSERT INTO pdf_order(id,buyer,lang,visit,amount,state,expires,terms,artifact,artifact_until)
                VALUES(?,?,?,?,?,'offered',?,?,?,?)
            """, (oid, user, lang, visit, amount, now+QUOTE_TTL, terms, self.cipher.encrypt(pdf), now+QUOTE_TTL))
            return Order(oid, user, lang, amount, "offered", now+QUOTE_TTL, terms)

    def issue(self, oid: str, user: int, amount: int, terms: str) -> Order | None:
        now = int(self.clock())
        with self._tx() as db:
            db.execute("""
                UPDATE pdf_order SET state='issued', issued_at=?
                WHERE id=? AND buyer=? AND state='offered' AND amount=? AND terms=?
                    AND expires>? AND artifact IS NOT NULL
            """, (now, oid, user, amount, terms, now))
            row = db.execute("""
                SELECT * FROM pdf_order WHERE id=? AND buyer=? AND state='issued' AND amount=? AND terms=?
                  AND expires>? AND artifact IS NOT NULL
            """, (oid, user, amount, terms, now)).fetchone()
            return self._order(row) if row else None

    def approve(self, oid: str, user: int, currency: str, amount: int, checkout_id: str) -> bool:
        if currency != CURRENCY or not checkout_id or len(checkout_id) > 160:
            return False
        now = int(self.clock())
        with self._tx() as db:
            row = db.execute("SELECT * FROM pdf_order WHERE id=? AND buyer=? AND amount=? AND currency=?",
                             (oid, user, amount, currency)).fetchone()
            if not row or row["expires"] <= now or row["artifact"] is None:
                return False
            if row["state"] == "approved":
                return row["checkout_id"] == checkout_id
            if row["state"] != "issued":
                return False
            try:
                return bool(db.execute("""
                    UPDATE pdf_order SET state='approved', checkout_id=?, artifact_until=?
                    WHERE id=? AND state='issued'
                """, (checkout_id, now+APPROVED_ARTIFACT_TTL, oid)).rowcount)
            except sqlite3.IntegrityError:
                return False

    def settle(self, oid: str, user: int, currency: str, amount: int, charge: str) -> tuple[Order, bool] | None:
        if currency != CURRENCY or not charge or len(charge) > 256:
            return None
        now = int(self.clock())
        with self._tx() as db:
            row = db.execute("SELECT * FROM pdf_order WHERE id=? AND buyer=? AND amount=? AND currency=?",
                             (oid, user, amount, currency)).fetchone()
            if not row:
                return None
            if row["state"] == "paid" and row["charge"] == charge:
                return self._order(row), row["delivered_at"] is None
            if row["state"] != "approved":
                return None
            try:
                db.execute("UPDATE pdf_order SET state='paid', charge=?, paid_at=?, artifact_until=? WHERE id=?",
                           (charge, now, now+RESEND_TTL, oid))
            except sqlite3.IntegrityError:
                return None
            settled = db.execute("SELECT * FROM pdf_order WHERE id=?", (oid,)).fetchone()
            return self._order(settled), True

    def receipt(self, user: int, oid: str | None = None) -> tuple[Order, bytes | None] | None:
        now = int(self.clock())
        with self._tx() as db:
            row = db.execute("""
                SELECT * FROM pdf_order WHERE buyer=? AND state='paid' AND (? IS NULL OR id=?)
                ORDER BY paid_at DESC,rowid DESC LIMIT 1
            """, (user, oid, oid)).fetchone()
            if not row:
                return None
            data = None
            if row["artifact"] is not None and row["artifact_until"] > now:
                try:
                    data = self.cipher.decrypt(row["artifact"])
                except InvalidToken:
                    pass
            return self._order(row), data

    def mark_delivered(self, user: int, oid: str):
        with self._tx() as db:
            db.execute("UPDATE pdf_order SET delivered_at=? WHERE id=? AND buyer=? AND state='paid'",
                       (int(self.clock()), oid, user))

    def refund_details(self, oid: str) -> tuple[int, str] | None:
        with self._tx() as db:
            row = db.execute("SELECT buyer,charge FROM pdf_order WHERE id=? AND state='paid'", (oid,)).fetchone()
            return (row["buyer"], row["charge"]) if row else None

    def mark_refunded(self, oid: str, buyer: int, currency: str, amount: int, charge: str) -> bool:
        if currency != CURRENCY or not charge:
            return False
        with self._tx() as db:
            return bool(db.execute("""
                UPDATE pdf_order SET state='refunded', artifact=NULL
                WHERE id=? AND buyer=? AND amount=? AND charge=? AND state='paid'
            """, (oid, buyer, amount, charge)).rowcount)

    def confirm_abandoned(self, oid: str, buyer: int) -> bool:
        # Explicit operator action only after independently reconciling Stars.
        with self._tx() as db:
            return bool(db.execute("""
                UPDATE pdf_order SET state='abandoned', artifact=NULL
                WHERE id=? AND buyer=? AND state='approved' AND expires<?
            """, (oid, buyer, int(self.clock()))).rowcount)

    def prune(self):
        now = int(self.clock())
        with self._tx() as db:
            db.execute("DELETE FROM pdf_order WHERE state IN ('offered','issued') AND expires<=?", (now,))
            db.execute("UPDATE pdf_order SET artifact=NULL WHERE artifact IS NOT NULL AND artifact_until<=?", (now,))
