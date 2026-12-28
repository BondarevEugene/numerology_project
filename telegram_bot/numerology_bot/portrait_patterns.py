"""Versioned supplemental editorial data. No personal data or AI calls."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from numerology_bot.editorial import readonly_reader
from numerology_bot.social_knowledge import canonical, fingerprint

TABLE = "numerology_patterns_v1"
LOG = logging.getLogger(__name__)
ROOT = Path(__file__).parent
LINE_DIGITS = {
    "r1": (1, 4, 7),
    "r2": (2, 5, 8),
    "r3": (3, 6, 9),
    "c1": (1, 2, 3),
    "c2": (4, 5, 6),
    "c3": (7, 8, 9),
    "d1": (1, 5, 9),
    "d2": (7, 5, 3),
}
ROLES = ("Родитель", "Руководитель", "Подчинённый", "Друг")


def _text(value, cap):
    if not isinstance(value, str) or not value.strip() or len(value) > cap:
        raise ValueError("invalid editorial block")


def _fields(row, fields):
    if not isinstance(row, dict) or set(row) != set(fields):
        raise ValueError("invalid editorial schema")
    for key, cap in fields.items():
        _text(row[key], cap)


def validate(data):
    if not isinstance(data, dict) or set(data) != {"days", "lines", "roles", "pairs"}:
        raise ValueError("invalid publication")
    if set(data["days"]) != set(map(str, range(1, 32))):
        raise ValueError("31 birth dates required")
    for day, row in data["days"].items():
        if (
            type(row.get("number")) is not int
            or row["number"] != (int(day) - 1) % 9 + 1
        ):
            raise ValueError("birth day reduction")
        _fields(
            {k: v for k, v in row.items() if k != "number"},
            {"title": 100, "body": 620, "question": 200},
        )
    lines = data["lines"]
    if not isinstance(lines, list) or [row.get("key") for row in lines] != list(
        LINE_DIGITS
    ):
        raise ValueError("eight ordered matrix lines")
    for row in lines:
        if tuple(row["digits"]) != LINE_DIGITS[row["key"]]:
            raise ValueError("matrix geometry")
        _fields(
            {k: v for k, v in row.items() if k not in {"key", "digits"}},
            {
                "title": 100,
                "meaning": 200,
                "empty": 200,
                "partial": 200,
                "full": 200,
                "question": 200,
            },
        )
    if set(data["roles"]) != set(map(str, range(1, 10))):
        raise ValueError("nine role collections")
    for row in data["roles"].values():
        if (
            set(row) != {"roles", "shadows"}
            or len(row["roles"]) != 4
            or len(row["shadows"]) != 3
        ):
            raise ValueError("role collection")
        for item in row["roles"]:
            _fields(item, {"role": 45, "example": 320, "counterexample": 220})
        if len({item["role"] for item in row["roles"]}) != 4:
            raise ValueError("duplicate role")
        for item in row["shadows"]:
            _fields(
                item,
                {
                    "trigger": 200,
                    "reaction": 200,
                    "consequence": 200,
                    "action": 200,
                    "question": 200,
                },
            )
    if set(data["pairs"]) != {f"{a}-{b}" for a in range(1, 10) for b in range(a, 10)}:
        raise ValueError("45 unordered pairs required")
    for row in data["pairs"].values():
        _fields(
            row,
            {
                "title": 100,
                "family": 400,
                "friendship": 400,
                "work": 400,
                "conflict": 400,
                "agreement": 400,
            },
        )
    return data


def _read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def seed_patterns():
    data = _read("portrait_patterns_ru.json")
    data["roles"] = _read("portrait_roles_ru.json")
    data["pairs"] = _read("portrait_pairs_ru.json")
    return validate(data)


def records(data):
    validate(data)
    for kind, group in data.items():
        if kind == "lines":
            group = {row["key"]: row for row in group}
        for key, row in group.items():
            yield kind, key, row


def from_records(raw):
    data = dict(raw)
    data["lines"] = [data["lines"][key] for key in LINE_DIGITS]
    return validate(data)


def exact(data):
    validate(data)
    if fingerprint(data) != fingerprint(seed_patterns()):
        raise ValueError("publication does not match approved snapshot")
    return data


def open_patterns(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            kind TEXT NOT NULL, item_key TEXT NOT NULL, locale TEXT NOT NULL CHECK(locale='ru'),
            revision INTEGER NOT NULL CHECK(revision=1),
            content TEXT NOT NULL CHECK(json_valid(content)),
            PRIMARY KEY(kind,item_key,locale,revision))""")
        db.executemany(
            f"INSERT OR IGNORE INTO {TABLE} VALUES (?,?,'ru',1,?)",
            [
                (kind, key, canonical(row))
                for kind, key, row in records(seed_patterns())
            ],
        )
        raw = {}
        for kind, key, content in db.execute(
            f"SELECT kind,item_key,content FROM {TABLE} WHERE locale='ru' AND revision=1"
        ):
            raw.setdefault(kind, {})[key] = json.loads(content)
        return exact(from_records(raw))


def line_reading(counts, data):
    if len(counts) != 9 or any(type(v) is not int or v < 0 for v in counts):
        raise ValueError("invalid digit counts")
    results = []
    for line in data["lines"]:
        values = [counts[d - 1] for d in line["digits"]]
        filled = sum(v > 0 for v in values)
        band = "empty" if filled == 0 else "full" if filled == 3 else "partial"
        results.append(
            {**line, "counts": values, "filled": filled, "reading": line[band]}
        )
    return results


class PatternsCatalog:
    QUERY = """SELECT jsonb_object_agg(kind, records) AS records FROM (
        SELECT kind,jsonb_object_agg(item_key,content) AS records
        FROM public.numerology_patterns_v1 WHERE %s=1 AND locale=%s AND revision=1 GROUP BY kind
    ) AS groups"""

    def __init__(self, path, reader=None):
        self.path = path
        self.reader = reader
        self.cached = None
        self.expires = 0.0

    @classmethod
    def from_env(cls, path):
        dsn = os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "")
        reader = None
        if dsn and os.getenv("NUMEROLOGY_PERSONALITY_V2_ENABLED") == "1":
            try:
                reader = readonly_reader(dsn, query=cls.QUERY)
            except Exception:  # noqa: BLE001 - optional read-only connector; do not log credentials
                LOG.warning("Pattern catalog reader unavailable")
        return cls(path, reader)

    async def get(self):
        if self.cached is not None and time.monotonic() < self.expires:
            return self.cached
        if self.reader is not None:
            try:
                async with asyncio.timeout(2.5):
                    response = await self.reader(1, "ru")
                    data = exact(from_records(response["records"]))
                self.cached, self.expires = (data, "neon"), time.monotonic() + 300
                return self.cached
            except Exception:  # noqa: BLE001 - use immutable reserve
                LOG.warning(
                    "Pattern publication not available or differs from snapshot"
                )
        try:
            data = await asyncio.to_thread(open_patterns, self.path)
            source = "sqlite"
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            data, source = seed_patterns(), "bundled"
            LOG.warning("Pattern SQLite unavailable; using embedded snapshot")
        self.cached, self.expires = (data, source), time.monotonic() + 60
        return self.cached
