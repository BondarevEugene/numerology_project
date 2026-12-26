"""Versioned, non-personal editorial storage; no user records or dates."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
from collections.abc import Mapping
from contextlib import closing
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

from numerology_bot.editorial import readonly_reader
from numerology_bot.personality_v2 import Personality, validate

LOG = logging.getLogger(__name__)

TABLE = "numerology_knowledge_v1"
MATRIX_KEYS = ("title", "meaning", "empty", "one", "two", "many")
CASE_TITLES = ("Работа и ответственность", "Отношения и границы", "Личная практика")


def _load(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def seed_rows():
    base = _load("personality_v2_ru.json")
    depth = _load("personality_depth_ru.json")
    practice = _load("personality_practice_ru.json")
    matrix = _load("matrix_knowledge_ru.json")
    return {
        row["number"]: {"base": row, "depth": depth[str(row["number"])],
                        "practice": practice[str(row["number"])],
                        "cases": practice["contexts"][str(row["number"])],
                        "matrix": matrix[str(row["number"])]}
        for row in base
    }


def _valid_rows(rows):
    if not isinstance(rows, Mapping) or set(rows) != set(range(1, 10)):
        raise ValueError("Incomplete knowledge")
    for number, row in rows.items():
        if validate(row["base"], number, "ru") is None:
            raise ValueError("Invalid portrait")
        for key, count, bound in (("depth", 8, 1700), ("practice", 8, 700), ("cases", 3, 600)):
            values = row[key]
            if not isinstance(values, list) or len(values) != count or any(
                not isinstance(v, str) or not v.strip() or len(v) > bound for v in values
            ):
                raise ValueError("Invalid editorial text")
        matrix = row["matrix"]
        if set(matrix) != set(MATRIX_KEYS) or any(
            not isinstance(v, str) or not v.strip() or len(v) > 380 for v in matrix.values()
        ):
            raise ValueError("Invalid matrix text")
    return rows


def open_knowledge(path: str | Path):
    """Seed missing rows only; later editorial changes are never overwritten."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            number INTEGER NOT NULL CHECK(number BETWEEN 1 AND 9),
            locale TEXT NOT NULL CHECK(locale = 'ru'),
            revision INTEGER NOT NULL CHECK(revision = 1),
            content TEXT NOT NULL CHECK(json_valid(content)),
            PRIMARY KEY(number, locale, revision))""")
        if db.execute(f"SELECT count(*) FROM {TABLE} WHERE locale='ru' AND revision=1").fetchone()[0] < 9:
            db.executemany(f"INSERT OR IGNORE INTO {TABLE}(number, locale, revision, content) VALUES (?, 'ru', 1, ?)",
                           [(n, json.dumps(row, ensure_ascii=False)) for n, row in seed_rows().items()])
        rows = {n: json.loads(content) for n, content in db.execute(
            f"SELECT number, content FROM {TABLE} WHERE locale='ru' AND revision=1")}
    return _valid_rows(rows)


def enrich_from_rows(number: int, rows, remote: Personality | None = None):
    row = rows[number]
    personality = remote or validate(row["base"], number, "ru")
    if personality is None:
        raise ValueError("Missing portrait")
    return replace(personality, sections=tuple(
        (title, f"{body}\n\n{depth}\n\n{practice}")
        for (title, body), depth, practice in zip(
            personality.sections, row["depth"], row["practice"], strict=True)
    ))


def cases_from_rows(number, rows):
    return tuple(zip(CASE_TITLES, rows[number]["cases"], strict=True))


def matrix_reading(counts, rows=None):
    """Counts select editorial prompts, never scores or inferred actual traits."""
    rows = rows if rows is not None else seed_rows()
    result = []
    for number, count in enumerate(counts, 1):
        entry = rows[number]["matrix"]
        band = "empty" if count == 0 else "one" if count == 1 else "two" if count == 2 else "many"
        result.append({"number": number, "count": count, "title": entry["title"],
                       "meaning": entry["meaning"], "reflection": entry[band]})
    return tuple(result)


class KnowledgeCatalog:
    """Neon publication first, SQLite editorial database if not yet published."""
    QUERY = """
    SELECT jsonb_object_agg(number, content) AS records
    FROM public.numerology_knowledge_v1
    WHERE number >= %s AND locale=%s AND revision=1
    """

    def __init__(self, path, reader=None):
        self.path = path
        self.reader = reader
        self._cached = None
        self._expires = 0.0

    @classmethod
    def from_env(cls, path):
        reader = None
        dsn = os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "")
        if dsn and os.getenv("NUMEROLOGY_PERSONALITY_V2_ENABLED") == "1":
            try:
                reader = readonly_reader(dsn, query=cls.QUERY)
            except Exception:  # noqa: BLE001 - optional read-only catalog; suppress connection secrets
                LOG.warning("Knowledge Neon configuration unavailable")
        return cls(path, reader)

    async def get(self):
        if self.reader is not None:
            if self._cached is not None and time.monotonic() < self._expires:
                if self._cached[0] is not None:
                    return self._cached[0], "neon"
            else:
                try:
                    async with asyncio.timeout(2.5):
                        result = await self.reader(1, "ru")
                        rows = _valid_rows({int(n): row for n, row in result["records"].items()})
                    self._cached, self._expires = (rows,), time.monotonic() + 60
                    return rows, "neon"
                except Exception:  # noqa: BLE001 - optional read-only catalog; suppress connection secrets
                    self._cached, self._expires = (None,), time.monotonic() + 60
                    LOG.warning("Knowledge Neon publication unavailable; using local editorial database")
        return open_knowledge(self.path), "sqlite"


async def published_portrait(number, knowledge_catalog, previous_catalog=None):
    """Use the same publication for cabinet reading and laboratory."""
    rows, source = await knowledge_catalog.get()
    previous = await previous_catalog.get(number, "ru") if (
        source != "neon" and previous_catalog is not None
    ) else None
    return enrich_from_rows(number, rows, previous), "neon" if previous else source, rows, source
