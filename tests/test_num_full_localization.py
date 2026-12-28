"""Approved locale snapshots cover every day, preserving arithmetic and editorial text."""

import asyncio
import re
from datetime import date
from io import BytesIO

from numerology_bot.localized_catalog import LocalizedCatalog
from numerology_bot.portrait_report import load_report
from pypdf import PdfReader


def test_full_language_reports_every_day(tmp_path):
    async def run():
        catalog = LocalizedCatalog(tmp_path / "localized.sqlite3", ready=("uk", "en"))
        for locale in ("uk", "en"):
            for day in range(1, 32):
                report = await load_report(
                    date(2000, 1, day),
                    None,
                    None,
                    locale=locale,
                    localized_catalog=catalog,
                )
                assert report.facts.number == (day - 1) % 9 + 1
                assert report.locale == locale
                pages = PdfReader(BytesIO(report.render(sample=True))).pages
                assert len(pages) == 22
                text = " ".join(" ".join(p.extract_text().split()) for p in pages)
                if locale == "en":
                    assert re.search(r"[А-Яа-яЁёІіЇїЄєҐґ]", text) is None
                else:
                    assert re.search(r"[ЁёЫыЪъЭэ]", text) is None
                assert report.patterns["days"][str(day)]["title"] in text

    asyncio.run(run())
