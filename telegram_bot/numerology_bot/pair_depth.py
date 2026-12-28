"""Expanded pair examples in a separate immutable editorial publication."""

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

TABLE = "numerology_pair_depth_v1"
LOG = logging.getLogger(__name__)
KEYS = {f"{a}-{b}" for a in range(1, 10) for b in range(a, 10)}
TOPICS = {"family", "friendship", "work", "conflict", "agreement"}


def validate(data):
    if not isinstance(data, dict) or set(data) != KEYS:
        raise ValueError("45 pair examples required")
    for row in data.values():
        if (
            set(row) != {"examples", "questions"}
            or set(row["examples"]) != TOPICS
            or len(row["questions"]) != 3
        ):
            raise ValueError("pair depth schema")
        for value in row["examples"].values():
            if not isinstance(value, str) or not value.strip() or len(value) > 480:
                raise ValueError("pair example length")
        for question in row["questions"]:
            if (
                not isinstance(question, str)
                or not question.strip()
                or len(question) > 200
            ):
                raise ValueError("pair question length")
    return data


@lru_cache(maxsize=1)
def seed_depth():
    return validate(
        json.loads(
            Path(__file__)
            .with_name("portrait_pair_depth_ru.json")
            .read_text(encoding="utf-8")
        )
    )


def exact(data):
    validate(data)
    if fingerprint(data) != fingerprint(seed_depth()):
        raise ValueError("pair depth differs from approved snapshot")
    return data


def open_depth(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE}(
          pair_key TEXT NOT NULL, locale TEXT NOT NULL CHECK(locale='ru'), revision INTEGER NOT NULL CHECK(revision=1),
          content TEXT NOT NULL CHECK(json_valid(content)), PRIMARY KEY(pair_key,locale,revision))""")
        db.executemany(
            f"INSERT OR IGNORE INTO {TABLE} VALUES (?,'ru',1,?)",
            [(k, canonical(v)) for k, v in seed_depth().items()],
        )
        return exact(
            {
                k: json.loads(v)
                for k, v in db.execute(
                    f"SELECT pair_key,content FROM {TABLE} WHERE locale='ru' AND revision=1"
                )
            }
        )


class PairDepthCatalog:
    QUERY = f"""SELECT jsonb_object_agg(pair_key,content) AS records FROM public.{TABLE}
             WHERE %s=1 AND locale=%s AND revision=1"""

    def __init__(self, path, reader=None):
        self.path, self.reader = path, reader
        self.cached = None
        self.expires = 0.0

    @classmethod
    def from_env(cls, path):
        reader = None
        dsn = os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "")
        if dsn and os.getenv("NUMEROLOGY_PERSONALITY_V2_ENABLED") == "1":
            try:
                reader = readonly_reader(dsn, query=cls.QUERY)
            except Exception:  # noqa: BLE001
                LOG.warning("Pair depth remote reader unavailable")
        return cls(path, reader)

    async def get(self):
        if self.cached and time.monotonic() < self.expires:
            return self.cached
        if self.reader:
            try:
                async with asyncio.timeout(2.5):
                    response = await self.reader(1, "ru")
                    data = exact(response["records"])
                self.cached, self.expires = (data, "neon"), time.monotonic() + 300
                return self.cached
            except Exception:  # noqa: BLE001
                LOG.warning(
                    "Pair depth remote publication unavailable or differs from snapshot"
                )
        try:
            data, source = await asyncio.to_thread(open_depth, self.path), "sqlite"
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            data, source = seed_depth(), "bundled"
        self.cached, self.expires = (data, source), time.monotonic() + 60
        return self.cached
