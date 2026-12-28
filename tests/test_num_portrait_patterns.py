"""Whole publication, parity, and every birth-day layout."""

import asyncio
from datetime import date
from io import BytesIO

from numerology_bot.extended_pdf import ReportFacts, render_deep
from numerology_bot.knowledge_store import (
    cases_from_rows,
    enrich_from_rows,
    matrix_reading,
    seed_rows,
)
from numerology_bot.portrait_patterns import (
    PatternsCatalog,
    fingerprint,
    line_reading,
    records,
    seed_patterns,
)
from numerology_bot.social_knowledge import seed_social
from pypdf import PdfReader


def test_all_patterns_and_fallback(tmp_path):
    data = seed_patterns()
    assert len(list(records(data))) == 93
    raw = {}
    for group, key, row in records(data):
        raw.setdefault(group, {})[key] = row

    async def run():
        async def reader(number, locale):
            assert (number, locale) == (1, "ru")
            return {"records": raw}

        remote = PatternsCatalog(tmp_path / "local.sqlite3", reader)
        actual, source = await remote.get()
        assert source == "neon"
        assert fingerprint(actual) == fingerprint(data)

        async def broken(*args):
            raise OSError("offline")

        local = PatternsCatalog(tmp_path / "local.sqlite3", broken)
        actual, source = await local.get()
        assert source == "sqlite"
        assert fingerprint(actual) == fingerprint(data)
        # Corrupted cache database is not accepted as an alternative publication.
        (tmp_path / "corrupt.sqlite3").write_text("not a database")
        reserve = PatternsCatalog(tmp_path / "corrupt.sqlite3", broken)
        actual, source = await reserve.get()
        assert source == "bundled"
        assert fingerprint(actual) == fingerprint(data)

    asyncio.run(run())


def test_line_arithmetic_not_scores():
    lines = line_reading((2, 0, 1, 0, 3, 1, 0, 2, 0), seed_patterns())
    assert len(lines) == 8
    assert lines[0]["counts"] == [2, 0, 0]
    assert lines[0]["filled"] == 1 and lines[0]["reading"] == lines[0]["partial"]
    assert lines[4]["counts"] == [0, 3, 1]
    assert line_reading((0,) * 9, seed_patterns())[0]["reading"] == lines[0]["empty"]
    assert line_reading((1,) * 9, seed_patterns())[0]["reading"] == lines[0]["full"]


def test_every_day_full_report_has_all_additions():
    rows = seed_rows()
    patterns = seed_patterns()
    for day in range(1, 32):
        facts = ReportFacts.day(date(2000, 1, day))
        n = facts.number
        result = render_deep(
            facts,
            enrich_from_rows(n, rows),
            context_cases=cases_from_rows(n, rows),
            matrix_detail=matrix_reading(facts.counts, rows),
            social=seed_social()[n],
            patterns=patterns,
        )
        pdf = PdfReader(BytesIO(result))
        assert len(pdf.pages) == 22
        assert patterns["days"][str(day)]["title"] in pdf.pages[
            17
        ].extract_text().replace("\n", " ")
        assert "Линии психоматрицы" in pdf.pages[18].extract_text()
        assert "Контрпример" in pdf.pages[20].extract_text()
        assert "Альтернатива" in pdf.pages[21].extract_text()
