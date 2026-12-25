"""Comparison tests; pure arithmetic remains runnable without Flask."""
import importlib.util
import re
import sqlite3
import sys
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "numerology_project"))
sys.path.insert(0, str(ROOT / "development_portal"))

from compatibility_logic import calculate_pair_compatibility
from mind_logic import calculate_full_matrix_logic, sum_digits
from numerology_pair import calculate_comparison, compare_reports


class PairModelTest(unittest.TestCase):
    def test_matrix_comparison_never_counts_placeholder_as_digit(self):
        first = {"matrix": {"1": "-", "2": "22", "3": "3", "4": "44"}}
        second = {"matrix": {"1": "", "2": "2", "3": "3", "5": "5"}}
        comparison = compare_reports(first, second)
        self.assertEqual(comparison["shared"], ["2", "3"])
        self.assertEqual(comparison["first_only"], ["4"])
        self.assertEqual(comparison["second_only"], ["5"])
        self.assertEqual(comparison["absent"], ["1", "6", "7", "8", "9"])
        self.assertEqual(comparison["rows"][0]["first"], 0)
        self.assertEqual(comparison["rows"][1]["first"], 2)
        self.assertEqual(comparison["rows"][2]["description"], "Одинаковая частота")
        self.assertEqual(comparison["rows"][3]["state"], "first")
        self.assertEqual(comparison["rows"][4]["state"], "second")
        for forbidden in ("score", "percent", "compatibility"):
            self.assertNotIn(forbidden, comparison)

    def test_existing_legacy_algorithms_are_kept_separate(self):
        first = date(1992, 9, 14)
        second = date(1992, 7, 23)
        calls = []

        def adapter(birth, partner=None):
            calls.append((birth, partner))
            matrix, *_ = calculate_full_matrix_logic(birth.day, birth.month, birth.year)
            return {
                "number": str(sum_digits(birth.day + birth.month + birth.year)),
                "matrix": matrix,
                "pair": calculate_pair_compatibility(birth, partner)["arcane"] if partner else None,
            }

        result = calculate_comparison(first, second, adapter)
        self.assertEqual(calls, [(first, second), (second, None)])
        self.assertEqual((result["first"]["number"], result["second"]["number"]), ("8", "6"))
        self.assertEqual((result["first_day"], result["second_day"]), (5, 5))
        self.assertEqual(result["pair_arcane"], 10)
        self.assertEqual(len(result["comparison"]["rows"]), 9)


_FLASK = importlib.util.find_spec("flask") is not None


@unittest.skipUnless(_FLASK, "Flask unavailable on this executor")
class PairRouteTest(unittest.TestCase):
    def setUp(self):
        from werkzeug.test import Client
        from werkzeug.wrappers import Response

        from numerology_suite import create_app

        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / "portal.sqlite")
        self.client = Client(create_app({
            "TESTING": True,
            "DATABASE": self.database,
            "SECRET_KEY": "test-only-" + "s" * 32,
            "PILOT_CODE": "test-only-invite-long",
            "SESSION_COOKIE_SECURE": False,
        }), Response)
        self.page = self.client.get("/pair")
        self.csrf = re.search(r'name="csrf" value="([^"]+)"', self.page.text).group(1)
        self.data = {
            "csrf": self.csrf,
            "first_date": "1992-09-14",
            "second_date": "1992-07-23",
            "consent": "1",
        }

    def test_public_form_and_calculation_are_not_persisted(self):
        self.assertEqual(self.page.status_code, 200)
        self.assertIn("Две даты.", self.page.text)
        self.assertNotIn("Символический аркан пары", self.page.text)
        response = self.client.post("/pair", data=self.data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertEqual(response.headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("Символический аркан пары <span>10</span>", response.text)
        self.assertIn("2015 → 8", response.text)
        self.assertIn("2022 → 6", response.text)
        self.assertIn("14 → <b>5</b>", response.text)
        self.assertIn("23 → <b>5</b>", response.text)
        self.assertIn("Частоты по каждой цифре", response.text)
        self.assertNotIn("85%", response.text)
        self.assertNotIn("name=\"score\"", response.text)
        self.assertIn("Три темы для разговора", response.text)
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM numerology_reading").fetchone()[0], 0)
        # A new GET must not recover the POSTed dates, even in the same browser.
        fresh = self.client.get("/pair")
        self.assertNotIn("1992-09-14", fresh.text)
        self.assertNotIn("1992-07-23", fresh.text)

    def test_invalid_input_consent_and_csrf(self):
        result = self.client.post("/pair", data={**self.data, "consent": ""})
        self.assertEqual(result.status_code, 400)
        self.assertIn("есть согласие человека", result.text)
        invalid = self.client.post("/pair", data={**self.data, "second_date": "2020-02-31"})
        self.assertEqual(invalid.status_code, 400)
        self.assertNotIn("Символический аркан пары", invalid.text)
        bad_csrf = self.client.post("/pair", data={**self.data, "csrf": "invalid"})
        self.assertEqual(bad_csrf.status_code, 400)
        malicious = self.client.post("/pair", data={**self.data, "second_date": "<script>alert(1)</script>"})
        self.assertEqual(malicious.status_code, 400)
        self.assertNotIn("<script>alert(1)</script>", malicious.text)


if __name__ == "__main__":
    unittest.main()
