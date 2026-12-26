"""Read only the approved versioned Russian editorial catalog, never customer data."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from unicodedata import category

from psycopg import Error

from numerology_bot.editorial import readonly_reader

LOG = logging.getLogger("numerology.personality")
QUERY = """
SELECT number, locale, revision, title, content
FROM public.numerologics_personality_v2
WHERE number = %s AND locale = %s AND revision = 2
"""
KEYS = ("inner", "strength", "shadow", "relationships", "realization", "growth", "situation", "reflection")
VISUAL = ("strength", "shadow", "growth", "example_helpful", "example_excess", "example_action")


@dataclass(frozen=True, slots=True)
class Personality:
    number: int
    title: str
    theme: str
    motto: str
    cycle: tuple[tuple[int, str], ...]
    sections: tuple[tuple[str, str], ...]
    visual: tuple[str, ...]


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError
    if any(category(c).startswith("C") for c in value):
        raise ValueError
    return value.strip()


def validate(row, number, locale) -> Personality | None:
    """Check identity, exact revision, cycle and layout bounds before rendering."""
    if type(number) is not int or not 1 <= number <= 9 or locale != "ru":
        return None
    try:
        if (not isinstance(row, Mapping) or type(row.get("number")) is not int
                or type(row.get("revision")) is not int or (row.get("number"), row.get("locale"), row.get("revision")) != (
            number, locale, 2
        )):
            return None
        data = row["content"]
        if not isinstance(data, Mapping):
            return None
        cycle = tuple((v["number"], _text(v["label"], 80)) for v in data["cycle"])
        if any(type(n) is not int for n, _ in cycle) or tuple(n for n, _ in cycle) != (number, (number + 2) % 9 + 1, (number + 5) % 9 + 1):
            return None
        sections = tuple((_text(data["sections"][key]["title"], 80),
                          _text(data["sections"][key]["body"], 1500)) for key in KEYS)
        visual = tuple(_text(data["visual"][key], 100) for key in VISUAL)
        return Personality(number, _text(row["title"], 100), _text(data["theme"], 120),
                           _text(data["motto"], 220), cycle, sections, visual)
    except (TypeError, KeyError, ValueError, AttributeError):
        return None


class PersonalityCatalog:
    def __init__(self, read=None):
        self._read = read

    @classmethod
    def from_env(cls):
        # Explicit rollout. No connection changes to the existing short catalog.
        if os.getenv("NUMEROLOGY_PERSONALITY_V2_ENABLED") != "1":
            return cls()
        dsn = os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "").strip()
        if not dsn:
            return cls()
        try:
            return cls(readonly_reader(dsn, query=QUERY))
        except (ValueError, Error):
            LOG.warning("Extended catalog is unavailable (configuration)")
            return cls()

    async def get(self, number: int, locale: str) -> Personality | None:
        if self._read is None or locale != "ru" or type(number) is not int or not 1 <= number <= 9:
            return None
        try:
            async with asyncio.timeout(2.5):
                result = validate(await self._read(number, locale), number, locale)
                if result is None:
                    LOG.warning("Extended catalog row unavailable (missing or invalid)")
                return result
        except Exception:  # noqa: BLE001 - optional catalog, no DSN or raw error in logs
            LOG.warning("Extended catalog is unavailable (read)")
            return None


@lru_cache(maxsize=1)
def bundled_personalities() -> dict[int, Personality]:
    """Approved revision 2, identical to the imported editorial seed."""
    rows = json.loads(Path(__file__).with_name("personality_v2_ru.json").read_text(encoding="utf-8"))
    result = {}
    for row in rows:
        number = row["number"]
        personality = validate(row, number, "ru")
        if personality is None or number in result:
            raise ValueError("Invalid bundled editorial catalog")
        result[number] = personality
    if set(result) != set(range(1, 10)):
        raise ValueError("Incomplete bundled editorial catalog")
    return result


@lru_cache(maxsize=1)
def _practice_notes():
    return json.loads(Path(__file__).with_name("personality_practice_ru.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _depth_notes():
    return json.loads(Path(__file__).with_name("personality_depth_ru.json").read_text(encoding="utf-8"))


def _enrich(personality: Personality) -> Personality:
    """Additional practical examples; the approved Neon text remains verbatim."""
    notes = _practice_notes()[str(personality.number)]
    depth = _depth_notes()[str(personality.number)]
    return replace(personality, sections=tuple(
        (title, f"{body}\n\n{detailed}\n\n{note}")
        for (title, body), detailed, note in zip(personality.sections, depth, notes, strict=True)
    ))


async def portal_personality(number: int, catalog: PersonalityCatalog | None = None) -> tuple[Personality, str]:
    """Neon first; the exact approved snapshot keeps the full report usable."""
    if catalog is not None:
        remote = await catalog.get(number, "ru")
        if remote is not None:
            return _enrich(remote), "neon"
    return _enrich(bundled_personalities()[number]), "snapshot"

def context_cases(number: int) -> tuple[tuple[str, str], ...]:
    """Concrete situations for the ninth page and the web portrait."""
    return tuple(zip(
        ("Работа и ответственность", "Отношения и границы", "Личная практика"),
        _practice_notes()["contexts"][str(number)], strict=True,
    ))
