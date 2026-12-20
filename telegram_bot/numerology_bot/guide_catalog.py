"""Public, localized magazine data. No user answers or birth dates are queried."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from time import monotonic
from unicodedata import category
from urllib.parse import urlsplit

from psycopg import Error

from numerology_bot.editorial import LOCALES, readonly_reader

LOG = logging.getLogger("numerology.guide")
QUERY = "SELECT content FROM public.numerologics_guide_v1 WHERE number = %s AND locale = %s"
HOSTS = frozenset({
    "mathshistory.st-andrews.ac.uk", "www.nps.gov", "home.nps.gov", "darwinproject.ac.uk",
    "www.darwinproject.ac.uk", "montessori-ami.org", "www.montessori-ami.org", "www.uzh.ch",
    "www.rosalindfranklin.edu", "www.sciencemuseum.org.uk", "omalley.nelsonmandela.org", "sites.pitt.edu",
})
PAGED_SOURCE_HOSTS = frozenset({"darwinproject.ac.uk", "www.darwinproject.ac.uk", "www.sciencemuseum.org.uk"})
ASSET = Path(__file__).with_name("guide_v1.json")
STORY = {"name": 85, "dob_display": 60, "hook": 260, "body": 1250, "question": 280,
         "source_url": 300, "source_label": 70}
SCENE = {"question": 410, "skill": 120, "if_then": 340, "observe": 285}
CHOICE = {"label": 60, "feedback": 400}


@dataclass(frozen=True, slots=True)
class Story:
    name: str
    dob_display: str
    hook: str
    body: str
    question: str
    source_url: str
    source_label: str


@dataclass(frozen=True, slots=True)
class Choice:
    label: str
    feedback: str


@dataclass(frozen=True, slots=True)
class Scene:
    question: str
    choices: tuple[Choice, ...]
    skill: str
    if_then: str
    observe: str


@dataclass(frozen=True, slots=True)
class Guide:
    story: Story
    scene: Scene


def _fields(data, limits):
    if not isinstance(data, Mapping) or set(data) != set(limits):
        raise ValueError
    for key, maximum in limits.items():
        value = data[key]
        if (type(value) is not str or not value.strip() or len(value) > maximum
                or any(category(char)[0] == "C" and char != "\n" for char in value)):
            raise ValueError
    return data


def validate(payload) -> Guide | None:
    try:
        if not isinstance(payload, Mapping) or set(payload) != {"story", "scene"}:
            return None
        story = Story(**_fields(payload["story"], STORY))
        uri = urlsplit(story.source_url)
        if (uri.scheme != "https" or uri.netloc not in HOSTS or not uri.path.startswith("/")
                or uri.query or (uri.fragment and not (
                    uri.netloc in PAGED_SOURCE_HOSTS and re.fullmatch(r"page=[1-9][0-9]{0,2}", uri.fragment)
                )) or any(ord(c) <= 32 or c == "\\" for c in story.source_url)):
            return None
        scene = payload["scene"]
        if not isinstance(scene, Mapping):
            return None
        plain = _fields({k: v for k, v in scene.items() if k != "choices"}, SCENE)
        if type(scene.get("choices")) is not list or len(scene["choices"]) != 3:
            return None
        choices = tuple(Choice(**_fields(item, CHOICE)) for item in scene["choices"])
        if len({item.label.casefold() for item in choices}) != 3:
            return None
        return Guide(story, Scene(choices=choices, **plain))
    except ValueError:
        return None


@lru_cache(maxsize=1)
def bundled() -> dict[tuple[int, str], Guide]:
    try:
        rows = json.loads(ASSET.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    result = {}
    if not isinstance(rows, list):
        return result
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        number, locale = row.get("number"), row.get("locale")
        guide = validate(row.get("content"))
        if guide and type(number) is int and 1 <= number <= 9 and locale in LOCALES:
            result[number, locale] = guide
    return result


class GuideCatalog:
    def __init__(self, read=None, *, timeout=1, clock=monotonic, fallback=bundled):
        self._read = read
        self._timeout = timeout
        self._clock = clock
        self._fallback = fallback
        self._retry_after = 0.0
        self._cache: dict[tuple[int, str], tuple[float, Guide | None]] = {}
        self._lock = asyncio.Lock()
        self._verified = False

    @classmethod
    def from_env(cls):
        dsn = os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "").strip()
        try:
            return cls(readonly_reader(dsn, query=QUERY) if dsn else None)
        except (ValueError, Error):
            return cls()

    async def get(self, number, locale):
        key = (number, locale)
        if type(number) is not int or not 1 <= number <= 9 or locale not in LOCALES:
            return None
        fallback = self._fallback().get(key)
        if self._read is None or self._retry_after > self._clock():
            return fallback
        until, published = self._cache.get(key, (0.0, None))
        if until > self._clock():
            return published or fallback
        if self._lock.locked():
            return fallback
        async with self._lock:
            try:
                async with asyncio.timeout(self._timeout):
                    row = await self._read(*key)
                    published = validate(row.get("content")) if isinstance(row, Mapping) else None
            except Exception:  # noqa: BLE001 - optional supplemental table, no raw driver messages
                LOG.info("Magazine database unavailable; using bundled cards")
                self._retry_after = self._clock() + 30
                return fallback
            self._cache[key] = self._clock() + (300 if published else 30), published
            if published and not self._verified:
                LOG.info("Magazine database read verified (source=database)")
                self._verified = True
            return published or fallback
