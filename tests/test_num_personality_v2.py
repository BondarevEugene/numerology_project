"""Extended editorial route, both formulas, bounded catalog, no network."""
import asyncio
import re
import unittest
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from numerology_suite import create_app  # suite sets the explicit shared module roots

# isort: split
from numerology_bot.extended_pdf import ReportFacts, render_deep, render_extended
from numerology_bot.personality_v2 import KEYS, VISUAL, PersonalityCatalog, context_cases, portal_personality, validate
from pypdf import PdfReader
from werkzeug.test import Client
from werkzeug.wrappers import Response


def fixture(n):
    return {
        "number": n, "locale": "ru", "revision": 2, "title": "Тестовый портрет",
        "content": {
            "theme": "Тестовая тема", "motto": "Тестовый заголовок",
            "cycle": [{"number": x, "label": "Тестовая тема"} for x in (n, (n+2)%9+1, (n+5)%9+1)],
            "sections": {k: {"title": f"Раздел {i}", "body": f"Проверка текста {i}."}
                         for i, k in enumerate(KEYS, 1)},
            "visual": {k: "Тестовая карточка" for k in VISUAL},
        }
    }


class ExtendedTests(unittest.TestCase):
    def test_every_number_uses_ten_pages_and_preserves_sections(self):
        for n in range(1, 10):
            p = validate(fixture(n), n, "ru")
            assert p is not None
            doc = PdfReader(BytesIO(render_extended(ReportFacts.day(date(2000, 2, n)), p)))
            assert len(doc.pages) == 10
            text = "\n".join(page.extract_text() for page in doc.pages)
            for i in range(1, 9):
                assert f"Проверка текста {i}." in text

    def test_reject_bad_catalog_and_language(self):
        for bad in (None, {}, {"number": 2}, {**fixture(1), "revision": 3}):
            assert validate(bad, 1, "ru") is None
        row = fixture(1)
        row["content"]["cycle"][1]["number"] = 9
        assert validate(row, 1, "ru") is None
        assert validate(fixture(1), 1, "uk") is None
        assert asyncio.run(PersonalityCatalog().get(1, "ru")) is None
        async def broken(*_):
            raise OSError("fixture only")
        assert asyncio.run(PersonalityCatalog(broken).get(1, "ru")) is None

    def test_portal_owner_route_and_single_formula(self):
        seen = []
        async def read(number, locale):
            seen.append((number, locale))
            return fixture(number)
        with TemporaryDirectory() as folder:
            client = Client(create_app({"TESTING": True, "DATABASE": str(Path(folder)/"p.sqlite"),
                "SECRET_KEY": "test-key-"+"x"*32, "PILOT_CODE": "test-only-invite",
                "SESSION_COOKIE_SECURE": False, "PERSONALITY_V2_ENABLED": True,
                "PERSONALITY_V2_CATALOG": PersonalityCatalog(read)}), Response)
            assert client.get("/cabinet/reading").status_code == 302
            page = client.get("/register")
            csrf = re.search(r'name="csrf" value="([^"]+)"',page.text)[1]
            assert client.post("/register",data={"csrf":csrf,"login":"demo","password":"test-only-password-123",
                "invite":"test-only-invite"}).status_code == 303
            page = client.get("/cabinet/reading")
            csrf = re.search(r'name="csrf" value="([^"]+)"',page.text)[1]
            for action, n in (("pdf_v2_day",8),("pdf",8)):
                result = client.post("/cabinet/reading",data={"csrf":csrf,"birth":"2000-02-17","action":action})
                assert result.status_code == 200
                assert len(PdfReader(BytesIO(result.data)).pages) == 10
                assert seen[-1] == (n,"ru")
            assert len(seen) == 2
            preview = client.post("/cabinet/reading", data={"csrf":csrf,"birth":"2000-02-17","action":"preview"})
            assert preview.status_code == 200
            assert "1 + 7 = 8" in preview.text
            assert "Проверка текста 8." in preview.text
            assert "pdf_v2_full" not in preview.text
            assert "актуальная база знаний Neon" in preview.text
            assert client.post("/cabinet/reading",data={"csrf":csrf,"birth":"2000-02-17","action":"pdf_v2_full"}).status_code == 400

    def test_real_snapshot_all_nine_detailed_pdf(self):
        for number in range(1, 10):
            p, source = asyncio.run(portal_personality(number))
            assert source == "snapshot"
            assert sum(len(body) for _, body in p.sections) > 8400
            result = PdfReader(BytesIO(render_deep(ReportFacts.day(date(2000, 2, number)), p, context_cases=context_cases(number))))
            assert len(result.pages) == 10
            text = " ".join(" ".join(page.extract_text().split()) for page in result.pages)
            for _, body in p.sections:
                for paragraph in body.split("\n\n"):
                    assert " ".join(paragraph.split()) in text

