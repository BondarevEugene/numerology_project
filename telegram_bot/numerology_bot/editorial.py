"""Read only the non-personal, edited archetype text; bundled copy remains the fallback."""
from __future__ import annotations

import asyncio
import logging
import os
import re
import socket
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from unicodedata import category

from psycopg import AsyncConnection, Error, OperationalError
from psycopg.conninfo import conninfo_to_dict
from psycopg.errors import ConnectionTimeout
from psycopg.rows import dict_row

LOG = logging.getLogger("numerology.editorial")
LOCALES = ("ru", "uk", "en")
LIMITS = {"title": 44, "describing": 450, "action_power": 130, "shadow_side": 145, "growth_point": 200}
QUERY = """
SELECT number, locale, title, describing, action_power, shadow_side, growth_point
FROM public.numerologics_editorial_v1
WHERE number = %s AND locale = %s
"""
INTERACTIVE_TIMEOUT = 1.5
READ_TIMEOUT = 7
CACHE_TTL = 300
RETRY_TTL = 30
DISTRO_CA_BUNDLE = Path("/etc/ssl/certs/ca-certificates.crt")


@dataclass(frozen=True, slots=True)
class Editorial:
    number: int
    locale: str
    title: str
    describing: str
    action_power: str
    shadow_side: str
    growth_point: str


def validate(row, number, locale) -> Editorial | None:
    if (not isinstance(row, Mapping) or type(row.get("number")) is not int
            or row["number"] != number or row.get("locale") != locale):
        return None
    fields = {}
    for name, limit in LIMITS.items():
        raw = row.get(name)
        if type(raw) is not str or len(raw) > limit or any(category(c)[0] == "C" for c in raw):
            return None
        value = " ".join(raw.split())
        if not value:
            return None
        fields[name] = value
    return Editorial(number, locale, **fields)


SQLSTATE_CATEGORIES = {
    "28P01": "authentication",
    "28000": "authentication",
    "42501": "permissions",
    "42P01": "table_missing",
    "42703": "column_missing",
    "3D000": "database_missing",
    "57014": "query_timeout",
    "08001": "transport",
    "08006": "transport",
}


def _category(error: Exception) -> str:
    if isinstance(error, (TimeoutError, ConnectionTimeout)):
        return "timeout"
    if isinstance(error, Error) and error.sqlstate in SQLSTATE_CATEGORIES:
        return SQLSTATE_CATEGORIES[error.sqlstate]
    if isinstance(error, (OperationalError, OSError)):
        # libpq often provides no structured SQLSTATE for a startup error;
        # credentials, TLS and networking cannot be distinguished without parsing raw text.
        return "transport_or_handshake"
    return "other"


# libpq can surface a plain OperationalError during connection setup even when
# PostgreSQL supplied a useful reason. These allow-listed English signatures
# map to static codes only; the message is never attached to our error or logs.
_CONNECT_SIGNATURES = tuple((re.compile(pattern, re.IGNORECASE), value) for pattern, value in (
    (r'\bfatal:\s+password authentication failed for user\b', "password_authentication"),
    (r'\bfatal:\s+role "[^"\r\n]*" (?:does not exist|is not permitted to log in)\b', "role_unavailable"),
    (r'\bfatal:\s+database "[^"\r\n]*" does not exist\b', "database_missing"),
    (r'\b(?:server|ssl) certificate[^\r\n]* does not match host name\b', "tls_hostname"),
    ((r'\b(?:certificate verify failed|could not load system root certificate paths|'
     r'could not read root certificate file|root certificate file "[^"\r\n]*" does not exist)\b'), "tls_trust"),
    (r'\b(?:channel binding (?:is )?required|scram channel binding check failed)\b', "channel_binding"),
    ((r'\b(?:could not translate host name|failed to resolve host|'
     r'temporary failure in name resolution|name or service not known)\b'), "dns"),
    (r'\bconnection refused\b', "connection_refused"),
    ((r'\b(?:this ip address is not allowed to connect to this endpoint|'
     r'ip address [\da-f:.]+ is not allowed to connect to this endpoint)\b'), "ip_not_allowed"),
    (r'\b(?:endpoint is disabled|endpoint has been disabled|endpoint is not active)\b', "endpoint_unavailable"),
    (r'\b(?:connection timed out|timeout expired)\b', "timeout"),
))


def _connect_category(error: Exception) -> str:
    if isinstance(error, socket.gaierror):
        return "dns"
    if isinstance(error, ConnectionRefusedError):
        return "connection_refused"
    # Keep structured diagnoses for all but the broad transport/auth families.
    reason = _category(error)
    if reason not in {"transport", "transport_or_handshake", "authentication"}:
        return reason
    detail = str(error)[:4096]
    for signature, code in _CONNECT_SIGNATURES:
        if signature.search(detail):
            return code
    return reason


class _ReadFailure(Exception):
    def __init__(self, stage: str, reason: str):
        super().__init__()
        self.stage = stage
        self.reason = reason


def _root_cert() -> str:
    # The binary wheel can link OpenSSL built with its own default directories
    # rather than Debian's system store. Prefer the installed distro CA bundle.
    return str(DISTRO_CA_BUNDLE) if DISTRO_CA_BUNDLE.is_file() else "system"


def readonly_reader(dsn: str, *, query=QUERY):
    if not dsn.startswith(("postgresql://", "postgres://")):
        raise ValueError
    params = conninfo_to_dict(dsn)
    if (not all(params.get(key) for key in ("host", "dbname", "user", "password"))
            or "," in params["host"]
            or set(params) - {"host", "port", "dbname", "user", "password", "sslmode", "channel_binding"}):
        raise ValueError
    params.update(sslmode="verify-full", sslrootcert=_root_cert(), channel_binding="require",
                  gssencmode="disable", connect_timeout=5)

    async def read(number, locale):
        try:
            connection = await AsyncConnection.connect(**params, row_factory=dict_row)
        except (Error, OSError) as error:
            raise _ReadFailure("connect", _connect_category(error)) from None
        try:
            async with connection:
                await connection.execute("SET TRANSACTION READ ONLY")
                await connection.execute("SET LOCAL statement_timeout = '1000ms'")
                cursor = await connection.execute(query, (number, locale))
                return await cursor.fetchone()
        except (Error, OSError) as error:
            raise _ReadFailure("query", _category(error)) from None
    return read


class EditorialCatalog:
    def __init__(self, read: Callable[[int, str], Awaitable[Mapping | None]] | None = None, *,
                 clock=time.monotonic, timeout=READ_TIMEOUT, interactive_timeout=INTERACTIVE_TIMEOUT):
        self._read = read
        self._clock = clock
        self._timeout = timeout
        self._interactive_timeout = interactive_timeout
        self._cache: dict[tuple[int, str], tuple[float, Editorial | None]] = {}
        self._retry_after = 0.0
        self._inflight: asyncio.Task | None = None
        self._key: tuple[int, str] | None = None
        self._connection_verified = False

    @classmethod
    def from_env(cls):
        dsn = os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "").strip()
        if not dsn:
            return cls()
        try:
            return cls(readonly_reader(dsn))
        except (ValueError, Error):
            LOG.warning("Editorial database unavailable (stage=config reason=invalid_connection_config); using bundled text")
            return cls()

    async def _refresh(self, key) -> Editorial | None:
        started = time.monotonic()
        try:
            async with asyncio.timeout(self._timeout):
                row = await self._read(*key)
                data = validate(row, *key)
        except Exception as error:  # noqa: BLE001 - isolate optional remote source without logging any raw exception
            self._retry_after = self._clock() + RETRY_TTL
            self._connection_verified = False
            stage, reason = ((error.stage, error.reason) if isinstance(error, _ReadFailure)
                             else ("lookup", _category(error)))
            LOG.warning("Editorial database unavailable (stage=%s reason=%s elapsed_ms=%d); using bundled text",
                        stage, reason, round((time.monotonic() - started) * 1000))
            return None
        self._cache[key] = (self._clock() + (CACHE_TTL if data is not None else RETRY_TTL), data)
        self._retry_after = 0.0
        if data is None:
            LOG.warning("Editorial row unavailable (reason=%s); using bundled text",
                        "row_missing" if row is None else "row_invalid")
        elif not self._connection_verified:
            LOG.info("Editorial database read verified (source=database)")
            self._connection_verified = True
        return data

    def cached(self, number: int, locale: str) -> Editorial | None:
        until, value = self._cache.get((number, locale), (0.0, None))
        return value if until > self._clock() else None

    async def get(self, number: int, locale: str) -> Editorial | None:
        if self._read is None or type(number) is not int or not 1 <= number <= 9 or locale not in LOCALES:
            return None
        key = (number, locale)
        until, data = self._cache.get(key, (0.0, None))
        if until > self._clock():
            return data
        if self._retry_after > self._clock():
            return None
        if self._inflight is None or self._inflight.done():
            self._key = key
            self._inflight = asyncio.create_task(self._refresh(key))
        elif self._key != key:
            return None  # No queue or parallel DB work during a cold start.
        try:
            return await asyncio.wait_for(asyncio.shield(self._inflight), timeout=self._interactive_timeout)
        except TimeoutError:
            return None  # This chat can continue while one background retrieval warms the row.

    async def close(self):
        if self._inflight and not self._inflight.done():
            self._inflight.cancel()
            try:
                await self._inflight
            except asyncio.CancelledError:
                pass
