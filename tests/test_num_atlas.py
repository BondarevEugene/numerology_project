"""Actual integrated Flask client + mathematical invariant, no external access."""
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "numerology_project"))
sys.path.insert(0, str(ROOT / "development_portal"))

from numerology_atlas import DIGITS, LO_SHU, lo_shu_lines, number_entries


class AtlasModelTests(unittest.TestCase):
    def test_source_data_retained_exactly_and_links_unique(self):
        from content import ARCHETYPE_EXTRAS, ARCHETYPES
        from data import ARCHETYPE_EXTRAS as LEGACY_TABLE
        from data import PIF_DECODE

        entries = number_entries()
        self.assertEqual([e["number"] for e in entries], list(DIGITS))
        self.assertEqual(len({e["museum_url"] for e in entries}), 9)
        for entry in entries:
            key = str(entry["number"])
            self.assertEqual(entry["full_text"], ARCHETYPES[key]["full_text"])
            self.assertEqual(entry["title"], ARCHETYPES[key]["title"])
            self.assertEqual(entry["short_desc"], ARCHETYPES[key]["short_desc"])
            self.assertEqual(entry["arcane"], LEGACY_TABLE[key]["arcane"])
            self.assertEqual(entry["data_element"], LEGACY_TABLE[key]["element"])
            self.assertEqual(entry["content_element"], ARCHETYPE_EXTRAS[key]["element"])
            self.assertEqual(entry["matrix_term"], PIF_DECODE[key])
            self.assertRegex(entry["museum_url"], r"^https://www\.metmuseum\.org/art/collection/search/\d+$")
        self.assertEqual(entries[7]["accession"], "26.79.21(11)")

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_lo_shu_interaction_uses_real_js(self):
        result = subprocess.run(
            ["node", str(ROOT / "tests" / "num_atlas_dom_test.js")],
            check=False, capture_output=True, text=True, timeout=10
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_lo_shu_all_eight_sums_preserved_by_rotation(self):
        square = LO_SHU
        self.assertEqual(sorted(n for row in square for n in row), list(DIGITS))
        for _ in range(4):
            lines = lo_shu_lines(square)
            self.assertEqual(len({line["id"] for line in lines}), 8)
            self.assertEqual(len({line["indices"] for line in lines}), 8)
            self.assertTrue(all(line["total"] == 15 for line in lines))
            square = tuple(tuple(square[2 - c][r] for c in range(3)) for r in range(3))
        self.assertEqual(square, LO_SHU)


class AtlasWebTests(unittest.TestCase):
    def setUp(self):
        try:
            from werkzeug.test import Client
            from werkzeug.wrappers import Response

            from numerology_suite import create_app
        except ImportError as exc:
            self.skipTest(f"Flask/Werkzeug unavailable: {exc}")
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        settings = {
            "TESTING": True, "NUMEROLOGY_ATLAS_ENABLED": True,
            "DATABASE": str(Path(self.folder.name) / "portal.sqlite"),
            "SECRET_KEY": "test-only-" + "s" * 32,
            "PILOT_CODE": "test-only-invite-long",
            "SESSION_COOKIE_SECURE": False,
        }
        self.app = create_app(settings)
        self.client = Client(self.app, Response)
        self.settings = settings

    def test_public_atlas_links_and_original_details(self):
        response = self.client.get("/atlas")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Атлас чисел", response.text)
        self.assertEqual(response.text.count('class="na-number-card '), 9)
        self.assertIn("предсказанием", response.text)
        for entry in number_entries():
            number = entry["number"]
            page = self.client.get(f"/atlas/numbers/{number}")
            self.assertEqual(page.status_code, 200)
            self.assertIn(entry["title"], page.text)
            self.assertIn(entry["museum_url"], page.text)
            self.assertIn("не является", response.text)
            self.assertIn("content.py", page.text)
            self.assertIn("data.py", page.text)
            self.assertIn(entry["short_desc"], page.text)
        self.assertEqual(self.client.get("/atlas/numbers/0").status_code, 404)
        self.assertEqual(self.client.get("/atlas/numbers/10").status_code, 404)

    def test_historical_and_mathematical_exhibits_static_delivery(self):
        square = self.client.get("/atlas/lo-shu")
        self.assertEqual(square.status_code, 200)
        values = re.findall(r'data-na-value="(\d+)"', square.text)
        self.assertEqual(values, [str(n) for row in LO_SHU for n in row])
        self.assertEqual(square.text.count('data-na-equation>'), 8)
        self.assertIn("Ло Шу не равен психоматрице Numerology", square.text)
        self.assertIn("https://old.maa.org/", square.text)
        self.assertIn("default-src 'none'", square.headers["Content-Security-Policy"])
        css = self.client.get("/static/numerology-atlas.css")
        self.assertEqual(css.status_code, 200)
        self.assertIn("prefers-reduced-motion", css.text)
        css.close()
        js = self.client.get("/static/numerology-atlas.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn("rotate.addEventListener", js.text)
        js.close()
        page = self.client.get("/atlas/arcana")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.text.count('class="na-museum-card '), 9)
        self.assertIn("26.79.21(11)", page.text)
        self.assertIn("не репродукции", page.text)
        for entry in number_entries():
            self.assertIn(entry["museum_url"], page.text)
        self.assertIn(self.client.post("/atlas").status_code, (400, 405))

    def test_standalone_portal_does_not_enable_atlas(self):
        from app import create_app
        from werkzeug.test import Client
        from werkzeug.wrappers import Response

        standalone = Client(create_app(self.settings), Response)
        self.assertEqual(standalone.get("/atlas").status_code, 404)
        self.assertEqual(standalone.get("/atlas/numbers/1").status_code, 404)
        self.assertEqual(standalone.get("/atlas/lo-shu").status_code, 404)
        self.assertEqual(standalone.get("/atlas/arcana").status_code, 404)


if __name__ == "__main__":
    unittest.main()
