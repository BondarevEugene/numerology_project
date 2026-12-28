"""All-or-nothing, editorially approved UK/EN portrait publications.

The translated snapshot is independently versioned; it never borrows Russian
sections, nor overwrites any of the existing source catalogs. A language is
unavailable until all eight files and its matching reviewed manifest are present
and rollout is explicitly enabled. All persistent data is editorial, not user data.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from unicodedata import category

from numerology_bot.editorial import readonly_reader
from numerology_bot.knowledge_store import _valid_rows, enrich_from_rows, matrix_reading
from numerology_bot.personality_v2 import Personality
from numerology_bot.portrait_patterns import validate as validate_patterns
from numerology_bot.social_knowledge import canonical
from numerology_bot.social_knowledge import validate_rows as validate_social

ROOT = Path(__file__).parent
DRAFT_ROOT = ROOT / "localization_drafts"
TABLE = "numerology_localized_v1"
REVISION = 1
LOCALES = frozenset({"uk", "en"})
FILES = (
    "personality_v2",
    "personality_depth",
    "personality_practice",
    "matrix_knowledge",
    "social_knowledge",
    "portrait_patterns",
    "portrait_roles",
    "portrait_pairs",
)
CASE_LABELS = {
    "uk": ("Робота й відповідальність", "Стосунки та межі", "Особиста практика"),
    "en": (
        "Work and responsibility",
        "Relationships and boundaries",
        "Personal practice",
    ),
}
IMMUTABLE_STRINGS = frozenset({"key", "url", "source", "sha256", "birth"})
MAX_FILE_SIZE = 2_000_000
LOG = logging.getLogger("numerology.localization")


class LocalizationUnavailable(ValueError):
    """A requested complete, reviewed localization is unavailable."""


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate publication key")
        result[key] = value
    return result


def _read_json(path: Path):
    with path.open("rb") as file:
        data = file.read(MAX_FILE_SIZE + 1)
    if len(data) > MAX_FILE_SIZE:
        raise ValueError("publication file too large")
    return json.loads(data, object_pairs_hook=_no_duplicate_keys)


def _numbers(value):
    # Decimal punctuation is permitted to vary by locale, but the existing
    # numerical facts must not be altered.
    return [n.replace(",", ".") for n in re.findall(r"\d+(?:[.,]\d+)?", value)]


def _shape(reference, value, locale, trail=()):
    """Exact structural and immutable-field parity; no silent missing content."""
    if type(reference) is not type(value):
        raise ValueError("publication field type")
    if isinstance(reference, dict):
        if set(reference) != set(value):
            raise ValueError("publication field keys")
        for key in reference:
            _shape(reference[key], value[key], locale, (*trail, key))
    elif isinstance(reference, list):
        if len(reference) != len(value):
            raise ValueError("publication item count")
        for i, (before, after) in enumerate(zip(reference, value, strict=True)):
            _shape(before, after, locale, (*trail, i))
    elif not isinstance(reference, str):
        if reference != value:
            raise ValueError("publication immutable value")
    else:
        key = trail[-1] if trail else None
        if key == "locale":
            if value != locale:
                raise ValueError("publication language")
            return
        if key in IMMUTABLE_STRINGS or reference.startswith("https://"):
            if reference != value:
                raise ValueError("publication immutable string")
            return
        if not value.strip() or len(value) > 4000:
            raise ValueError("publication text bounds")
        if any(category(c).startswith("C") and c not in "\n\t" for c in value):
            raise ValueError("publication control characters")
        if (
            key == "fact"
            and _numbers(reference)
            and _numbers(reference) != _numbers(value)
        ):
            raise ValueError("publication factual figures")
        # This is only a guard against copied source paragraphs, not a
        # substitute for translator review (required by the manifest).
        if (
            value.strip() == reference.strip()
            and len(reference) > 40
            and re.search(r"[А-Яа-яЁё]", reference)
        ):
            raise ValueError("untranslated Russian paragraph")
        if locale == "en" and re.search(r"[А-Яа-яЁёІіЇїЄєҐґ]", value):
            raise ValueError("untranslated Cyrillic text")
        if locale == "uk" and re.search(r"[ЁёЪъЫыЭэ]", value):
            raise ValueError("Russian-only letters in Ukrainian text")


def _assemble(package, locale):
    rows = {}
    for item in package["personality_v2"]:
        number = item["number"]
        key = str(number)
        rows[number] = {
            "base": item,
            "depth": package["personality_depth"][key],
            "practice": package["personality_practice"][key],
            "cases": package["personality_practice"]["contexts"][key],
            "matrix": package["matrix_knowledge"][key],
        }
    social = {row["number"]: row for row in package["social_knowledge"]}
    patterns = {
        **package["portrait_patterns"],
        "roles": package["portrait_roles"],
        "pairs": package["portrait_pairs"],
    }
    # Reuse the RU renderer's language-neutral content/layout constraints,
    # without altering the actual localized row or its locale identifier.
    _valid_rows(
        {
            number: {**row, "base": {**row["base"], "locale": "ru"}}
            for number, row in rows.items()
        }
    )
    validate_social(social)
    validate_patterns(patterns)
    assert locale in LOCALES
    return rows, social, patterns


def validate_package(package, locale, *, reference_root=ROOT):
    """Validate complete structure against canonical RU, plus renderer bounds."""
    if (
        type(locale) is not str
        or locale not in LOCALES
        or not isinstance(package, dict)
        or set(package) != set(FILES)
    ):
        raise ValueError("incomplete localized publication")
    for name in FILES:
        reference = _read_json(Path(reference_root) / f"{name}_ru.json")
        _shape(reference, package[name], locale)
    _assemble(package, locale)
    return package


def load_package(root, locale, *, reference_root=ROOT):
    if type(locale) is not str or locale not in LOCALES:
        raise ValueError("unsupported publication language")
    files = {name: _read_json(Path(root) / f"{name}_{locale}.json") for name in FILES}
    return validate_package(files, locale, reference_root=reference_root)


def _digest(package):
    return hashlib.sha256(canonical(package).encode("utf-8")).hexdigest()


def source_fingerprint(reference_root=ROOT):
    """Bind a reviewed localized release to its exact author-source snapshot."""
    return _digest(
        {name: _read_json(Path(reference_root) / f"{name}_ru.json") for name in FILES}
    )


def package_fingerprint(root, locale, *, reference_root=ROOT):
    """Fingerprint a complete validated draft after human editorial review."""
    return _digest(load_package(root, locale, reference_root=reference_root))


@dataclass(frozen=True, slots=True)
class LocalizedPublication:
    locale: str
    source: str
    rows: dict
    social: dict
    patterns: dict
    fingerprint: str

    def personality(self, number: int) -> Personality:
        """Same layout-validated Personality fields, without mixed-language fallback."""
        if type(number) is not int or not 1 <= number <= 9:
            raise ValueError("portrait number")
        row = self.rows[number]
        translated = {**row, "base": {**row["base"], "locale": "ru"}}
        return enrich_from_rows(number, {number: translated})

    def cases(self, number: int):
        return tuple(
            zip(CASE_LABELS[self.locale], self.rows[number]["cases"], strict=True)
        )

    def matrix(self, counts):
        return matrix_reading(counts, self.rows)


def _publication(locale, source, package, digest):
    rows, social, patterns = _assemble(package, locale)
    return LocalizedPublication(locale, source, rows, social, patterns, digest)


def _approved(root, locale, reference_root):
    manifest = _read_json(Path(root) / "manifest.json")
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"revision", "source_fingerprint", "locales"}
        or type(manifest["revision"]) is not int
        or manifest["revision"] != REVISION
        or manifest["source_fingerprint"] != source_fingerprint(reference_root)
        or not isinstance(manifest["locales"], dict)
        or not set(manifest["locales"]) <= LOCALES
    ):
        raise ValueError("invalid localization manifest")
    digest = manifest["locales"].get(locale)
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("localization not reviewed")
    package = load_package(root, locale, reference_root=reference_root)
    if _digest(package) != digest:
        raise ValueError("localization manifest mismatch")
    return package, digest


def _open_snapshot(path, locale, package, digest):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE}(
            locale TEXT NOT NULL CHECK(locale IN ('uk','en')),
            revision INTEGER NOT NULL CHECK(revision=1),
            fingerprint TEXT NOT NULL,
            content TEXT NOT NULL CHECK(json_valid(content)),
            PRIMARY KEY(locale,revision,fingerprint))""")
        db.execute(
            f"INSERT OR IGNORE INTO {TABLE} VALUES(?,?,?,?)",
            (locale, REVISION, digest, canonical(package)),
        )
        stored = db.execute(
            f"SELECT content FROM {TABLE} WHERE locale=? AND revision=? AND fingerprint=?",
            (locale, REVISION, digest),
        ).fetchone()
        if stored is None:
            raise ValueError("snapshot absent")
        result = json.loads(stored[0], object_pairs_hook=_no_duplicate_keys)
        if _digest(result) != digest:
            raise ValueError("snapshot integrity")
        return result


class LocalizedCatalog:
    QUERY = f"""SELECT fingerprint, content FROM public.{TABLE}
        WHERE revision=%s AND locale=%s"""

    def __init__(
        self, path, *, root=DRAFT_ROOT, ready=(), reader=None, reference_root=ROOT
    ):
        self.path = path
        self.root = Path(root)
        self.ready = frozenset(ready) & LOCALES
        self.reader = reader
        self.reference_root = Path(reference_root)
        self.cached = {}

    @classmethod
    def from_env(cls, path, root=None):
        ready = {
            locale.strip()
            for locale in os.getenv("NUMEROLOGY_LOCALIZED_READY", "").split(",")
        } & LOCALES
        reader = None
        dsn = os.getenv("NUMEROLOGY_EDITORIAL_DATABASE_URL", "").strip()
        if ready and dsn:
            try:
                reader = readonly_reader(dsn, query=cls.QUERY)
            except Exception:  # noqa: BLE001 - optional connector; no credential logging
                LOG.warning("Localized editorial reader unavailable")
        return cls(path, root=root or DRAFT_ROOT, ready=ready, reader=reader)

    async def get(self, locale):
        if type(locale) is not str or locale not in self.ready:
            raise LocalizationUnavailable("Complete localization is not enabled")
        try:
            package, digest = await asyncio.to_thread(
                _approved, self.root, locale, self.reference_root
            )
        except (OSError, ValueError, TypeError, KeyError):
            raise LocalizationUnavailable(
                "Complete localization is not reviewed or is invalid"
            ) from None
        # Check the local manifest every time but avoid repeated large Neon reads.
        cached = self.cached.get(locale)
        if cached and cached[0] == digest and time.monotonic() < cached[1]:
            return cached[2]

        def remember(source, data, ttl):
            publication = _publication(locale, source, data, digest)
            self.cached[locale] = (digest, time.monotonic() + ttl, publication)
            return publication

        # Remote data is accepted only if identical to the entire approved
        # local publication, never as a source of individual missing sections.
        if self.reader is not None:
            try:
                async with asyncio.timeout(2.5):
                    result = await self.reader(REVISION, locale)
                if (
                    result["fingerprint"] != digest
                    or _digest(result["content"]) != digest
                ):
                    raise ValueError("remote publication mismatch")
                return remember("neon", result["content"], 300)
            except Exception:  # noqa: BLE001 - exact same-language reserve only
                LOG.warning("Localized Neon publication unavailable or differs")
        try:
            snapshot = await asyncio.to_thread(
                _open_snapshot, self.path, locale, package, digest
            )
            return remember("sqlite", snapshot, 60)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            LOG.warning(
                "Localized SQLite publication unavailable; using reviewed bundle"
            )
            return remember("bundled", package, 60)
