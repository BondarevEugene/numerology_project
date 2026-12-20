"""Read only the non-personal, edited archetype text; bundled copy remains the fallback."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from unicodedata import category

from psycopg import AsyncConnection, Error
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

LOG = logging.getLogger("numerology.editorial")
LOCALES = ("ru", "uk", "en")
LIMITS = {"title": 44, "describing": 450, "action_power": 130, "shadow_side": 145, "growth_point": 200}
QUERY = """
SELECT number, locale, title, describing, action_power, shadow_side, growth_point
FROM public.numerologics_editorial_v1
WHERE number = %s AND locale = %s
"""
READ_TIMEOUT = 1.5
CACHE_TTL = 300
RETRY_TTL = 30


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


def _reader(dsn: str):
    if not dsn.startswith(("postgresql://", "postgres://")):
        raise ValueError
    params = conninfo_to_dict(dsn)
    if (not all(params.get(key) for key in ("host", "dbname", "user", "password"))
            or "," in params["host"]
            or set(params) - {"host", "port", "dbname", "user", "password", "sslmode", "channel_binding"}):
        raise ValueError
    params.update(sslmode="verify-full", sslrootcert="system", channel_binding="require",
                  gssencmode="disable", connect_timeout=2)

    async def read(number, locale):
        async with await AsyncConnection.connect(**params, row_factory=dict_row) as connection:
            await connection.execute("SET TRANSACTION READ ONLY")
            await connection.execute("SET LOCAL statement_timeout = '1000ms'")
            cursor = await connection.execute(QUERY, (number, locale))
            return await cursor.fetchone()
    return read


class EditorialCatalog:
    def __init__(self, read: Callable[[int, str], Awaitable[Mapping | None]] | None = None, *,
                 clock=time.monotonic, timeout=READ_TIMEOUT):
        self._read = read
        self._clock = clock
        self._timeout = timeout
        self._cache: dict[tuple[int, str], tuple[float, Editorial | None]] = {}
        self._retry_after = 0.0
        self._lock = asyncio.Lock()

    @classmethod
    def from_env(cls):
        dsn = os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "").strip()
        if not dsn:
            return cls()
        try:
            return cls(_reader(dsn))
        except (ValueError, Error):
            LOG.warning("Editorial database not configured; using bundled text")
            return cls()

    async def get(self, number: int, locale: str) -> Editorial | None:
        if self._read is None or type(number) is not int or not 1 <= number <= 9 or locale not in LOCALES:
            return None
        key = (number, locale)

        def cached():
            until, data = self._cache.get(key, (0.0, None))
            return until > self._clock(), data

        hit, data = cached()
        if hit:
            return data
        if self._retry_after > self._clock():
            return None
        # A concurrent miss may fall back immediately instead of queueing behind Neon.
        if self._lock.locked():
            return None
        async with self._lock:
            try:
                async with asyncio.timeout(self._timeout):
                    data = validate(await self._read(number, locale), number, locale)
            except Exception:  # noqa: BLE001 - optional remote source must fall back and never leak DSN in logs
                self._retry_after = self._clock() + RETRY_TTL
                LOG.warning("Editorial database temporarily unavailable; using bundled text")
                return None
            self._cache[key] = (self._clock() + (CACHE_TTL if data is not None else RETRY_TTL), data)
            return data
