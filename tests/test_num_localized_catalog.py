"""All-or-nothing localized publication and immutable-source parity.

Fixtures are synthetic to test structural integrity only; they are never
published translations.
"""
import asyncio
import copy
import hashlib
import json
import sqlite3

import pytest
from numerology_bot.localized_catalog import (
    FILES,
    IMMUTABLE_STRINGS,
    ROOT,
    LocalizationUnavailable,
    LocalizedCatalog,
    _numbers,
    load_package,
    package_fingerprint,
    source_fingerprint,
    validate_package,
)


def synthetic(value, locale, trail=()):
    if isinstance(value, dict):
        return {key: synthetic(item, locale, (*trail, key)) for key, item in value.items()}
    if isinstance(value, list):
        return [synthetic(item, locale, (*trail, i)) for i, item in enumerate(value)]
    if not isinstance(value, str):
        return value
    key = trail[-1] if trail else None
    if key == "locale":
        return locale
    if key in IMMUTABLE_STRINGS or value.startswith("https://"):
        return value
    tag = hashlib.sha256(value.encode()).hexdigest()[:8]
    label = "Тест" if locale == "uk" else "Test"
    return f"{label} {tag}" if key != "fact" else " ".join((label, *_numbers(value)))


@pytest.fixture
def complete(tmp_path):
    root = tmp_path / "drafts"
    root.mkdir()
    for locale in ("uk", "en"):
        for name in FILES:
            raw = json.loads((ROOT / f"{name}_ru.json").read_text())
            path = root / f"{name}_{locale}.json"
            path.write_text(json.dumps(synthetic(raw, locale), ensure_ascii=False), encoding="utf-8")
    digests = {locale: package_fingerprint(root, locale) for locale in ("uk", "en")}
    (root / "manifest.json").write_text(
        json.dumps({"revision": 1, "source_fingerprint": source_fingerprint(), "locales": digests}), encoding="utf-8"
    )
    return root, digests


def test_explicit_gate_and_missing_locale_file(complete, tmp_path, monkeypatch):
    root, _ = complete
    monkeypatch.delenv("NUMEROLOGY_LOCALIZED_READY", raising=False)
    catalog = LocalizedCatalog.from_env(tmp_path / "reserve.sqlite", root)
    for locale in ("uk", "en", "ru"):
        with pytest.raises(LocalizationUnavailable):
            asyncio.run(catalog.get(locale))
    assert not (tmp_path / "reserve.sqlite").exists()
    (root / "portrait_pairs_uk.json").unlink()
    catalog = LocalizedCatalog(tmp_path / "reserve.sqlite", root=root, ready={"uk", "en"})
    with pytest.raises(LocalizationUnavailable):
        asyncio.run(catalog.get("uk"))
    assert asyncio.run(catalog.get("en")).locale == "en"


def test_manifest_and_wrong_locale_never_fall_back(complete, tmp_path):
    root, _ = complete
    catalog = LocalizedCatalog(tmp_path / "reserve.sqlite", root=root, ready={"uk"})
    assert asyncio.run(catalog.get("uk")).source == "sqlite"
    path = root / "personality_v2_uk.json"
    items = json.loads(path.read_text())
    items[0]["locale"] = "ru"
    path.write_text(json.dumps(items))
    # Even a correct old SQLite replica cannot activate without the complete
    # approved locale files, and there is no Russian substitution.
    with pytest.raises(LocalizationUnavailable):
        asyncio.run(catalog.get("uk"))


@pytest.mark.parametrize("mutation", [
    lambda p: p["social_knowledge"][0]["bios"][0].update(birth="2000-01-01"),
    lambda p: p["social_knowledge"][0]["bios"][0].update(url="https://example.com"),
    lambda p: p["social_knowledge"][0]["bios"][0].update(fact="Test 9999"),
    lambda p: p["social_knowledge"][0]["bios"][0].pop("analogy"),
    lambda p: p["social_knowledge"][0]["population"]["counts"].__setitem__(0, 55),
    lambda p: p["portrait_patterns"]["lines"][0]["digits"].reverse(),
    lambda p: p["portrait_patterns"]["days"]["31"].update(number=9),
    lambda p: p["portrait_pairs"].pop("1-9"),
    lambda p: p["personality_v2"][0]["content"]["cycle"][0].update(number=9),
    lambda p: p["personality_depth"]["1"].__setitem__(0, "Неперекладений текст"),
    lambda p: p["personality_practice"]["contexts"]["1"].pop(),
])
def test_shape_and_identifiers(complete, mutation):
    root, _ = complete
    package = load_package(root, "en")
    mutation(package)
    with pytest.raises(ValueError):
        validate_package(package, "en")


def test_manifest_drift_rejected(complete, tmp_path):
    root, _ = complete
    path = root / "portrait_pairs_uk.json"
    items = json.loads(path.read_text())
    items["1-1"]["family"] += " новий"
    path.write_text(json.dumps(items, ensure_ascii=False))
    with pytest.raises(LocalizationUnavailable):
        asyncio.run(LocalizedCatalog(tmp_path / "db", root=root, ready={"uk"}).get("uk"))


def test_complete_personality_and_neon_and_sqlite_exact(complete, tmp_path):
    root, digests = complete
    package = load_package(root, "uk")

    async def reader(revision, locale):
        assert (revision, locale) == (1, "uk")
        return {"fingerprint": digests[locale], "content": package}

    neon = asyncio.run(LocalizedCatalog(tmp_path / "cache", root=root, ready={"uk"}, reader=reader).get("uk"))
    assert (neon.locale, neon.source, neon.fingerprint) == ("uk", "neon", digests["uk"])
    assert len(neon.rows) == 9 and len(neon.social) == 9 and len(neon.patterns["pairs"]) == 45
    assert len(neon.patterns["days"]) == 31 and len(neon.patterns["lines"]) == 8
    p = neon.personality(8)
    assert (p.number, len(p.sections), len(p.visual)) == (8, 8, 6)
    assert p.cycle[0][0] == 8
    assert package["personality_depth"]["8"][0] in p.sections[0][1]
    assert neon.cases(8)[0][0] == "Робота й відповідальність"
    assert neon.matrix((1,) * 9)[7]["title"] == package["matrix_knowledge"]["8"]["title"]

    wrong = copy.deepcopy(package)
    wrong["portrait_pairs"]["1-1"]["family"] += " недійсний"

    async def drift(*_):
        return {"fingerprint": digests["uk"], "content": wrong}

    sqlite = asyncio.run(LocalizedCatalog(tmp_path / "cache", root=root, ready={"uk"}, reader=drift).get("uk"))
    assert (sqlite.locale, sqlite.source) == ("uk", "sqlite")
    assert sqlite.fingerprint == neon.fingerprint
    assert sqlite.rows == neon.rows and sqlite.social == neon.social and sqlite.patterns == neon.patterns
    with sqlite3.connect(tmp_path / "cache") as connection:
        connection.execute("UPDATE numerology_localized_v1 SET content='{}'")
    bundled = asyncio.run(LocalizedCatalog(tmp_path / "cache", root=root, ready={"uk"}, reader=drift).get("uk"))
    assert (bundled.locale, bundled.source) == ("uk", "bundled")
    assert bundled.rows == neon.rows


def test_reviewed_sql_export_only(complete):
    from scripts.export_numerology_localized_sql import statements

    root, digests = complete
    result = list(statements(root, ("uk", "en")))
    assert len(result) == 4
    assert result[0].startswith("CREATE TABLE IF NOT EXISTS public.numerology_localized_v1")
    assert digests["uk"] in result[1] and digests["en"] in result[2]
    assert "ON CONFLICT DO NOTHING" in result[1] and "AND content=payload" in result[2]
    assert result[-1] == "GRANT SELECT ON public.numerology_localized_v1 TO numerologics_reader"
    (root / "portrait_pairs_en.json").unlink()
    with pytest.raises(OSError):
        next(statements(root, ("uk", "en")))


def test_russian_only_letters_in_uk_rejected(complete):
    root, _ = complete
    data = load_package(root, "uk")
    data["personality_v2"][0]["title"] = "Скрытый"
    with pytest.raises(ValueError):
        validate_package(data, "uk")


def test_manifest_source_revision_mismatch(complete, tmp_path):
    root, _ = complete
    manifest = root / "manifest.json"
    data = json.loads(manifest.read_text())
    data["source_fingerprint"] = "0" * 64
    manifest.write_text(json.dumps(data))
    with pytest.raises(LocalizationUnavailable):
        asyncio.run(LocalizedCatalog(tmp_path / "db", root=root, ready={"uk"}).get("uk"))
