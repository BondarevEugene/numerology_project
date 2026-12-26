"""Database publishing, matrix semantics and full web/PDF pass."""
import asyncio
import json
import sqlite3
from datetime import date
from io import BytesIO

from numerology_bot.extended_pdf import ReportFacts, render_deep
from numerology_bot.knowledge_store import (
    KnowledgeCatalog,
    cases_from_rows,
    enrich_from_rows,
    matrix_reading,
    open_knowledge,
)
from pypdf import PdfReader

from numerology_suite import create_app  # noqa: F401


def test_seed_persists_editorial_edit_and_matrix_counts(tmp_path):
    path = tmp_path / "knowledge.sqlite3"
    rows = open_knowledge(path)
    rows[8]["matrix"]["empty"] = "Новая редакционная формулировка."
    rows[8]["depth"][0] = "Новая глава из базы данных."
    with sqlite3.connect(path) as db:
        db.execute("UPDATE numerology_knowledge_v1 SET content=? WHERE number=8",
                   (json.dumps(rows[8], ensure_ascii=False),))
    rows = open_knowledge(path)
    person = enrich_from_rows(8, rows)
    assert "Новая глава из базы данных." in person.sections[0][1]
    assert matrix_reading((0, 1, 2, 3, 3, 4, 0, 0, 0), rows)[7]["reflection"] == "Новая редакционная формулировка."
    for i in range(9):
        assert len({matrix_reading(tuple([n]*9), rows)[i]["reflection"] for n in (0,1,2,3)}) == 4


def test_neon_publication_preferred_without_personal_data(tmp_path):
    rows = open_knowledge(tmp_path / "local.sqlite")
    rows[8]["matrix"]["title"] = "Редакция Neon"
    calls = []
    async def read(number, locale):
        calls.append((number, locale))
        return {"records": {str(n): value for n, value in rows.items()}}
    catalog = KnowledgeCatalog(tmp_path / "local.sqlite", read)
    result, source = asyncio.run(catalog.get())
    assert source == "neon" and result[8]["matrix"]["title"] == "Редакция Neon"
    assert calls == [(1,"ru")]


def test_deep_full_matrix_pages(tmp_path):
    rows = open_knowledge(tmp_path / "knowledge.sqlite")
    for n in range(1,10):
        for birth in (date(2000,2,n), date(1999,9,n)):
            facts = ReportFacts.day(birth)
            matrix = matrix_reading(facts.counts, rows)
            report = PdfReader(BytesIO(render_deep(facts, enrich_from_rows(n, rows),
                context_cases=cases_from_rows(n, rows), matrix_detail=matrix)))
            assert len(report.pages) == 12
            assert all("Квадрат 3 × 3" in page.extract_text() for page in report.pages[10:])
            text = " ".join(" ".join(p.extract_text().split()) for p in report.pages[10:])
            for item in matrix:
                assert item["title"] in text
                assert " ".join(item["reflection"].split()) in text
