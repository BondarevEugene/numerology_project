"""Single-day pairing; date privacy and deterministic export."""
import importlib.util
import json
import re
import sqlite3
import sys
import unittest
from datetime import date
from io import BytesIO
from itertools import combinations_with_replacement
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "numerology_project"))
sys.path.insert(0, str(ROOT / "development_portal"))
sys.path.insert(0, str(ROOT / "telegram_bot"))

from numerology_bot.engine import calculate
from numerology_pair import PAIR_TOPICS, calculate_comparison, compare_reports
from pypdf import PdfReader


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

    def test_single_day_formula_and_exact_bot_matrices(self):
        first = date(1992, 9, 14)
        second = date(1992, 7, 23)
        result = calculate_comparison(first, second)
        self.assertEqual((result["first"]["number"], result["second"]["number"]), (5, 5))
        self.assertEqual((result["first"]["formula"], result["second"]["formula"]), ("14 → 5", "23 → 5"))
        self.assertEqual(result["pair_key"], "5-5")
        for label, birth in (("first", first), ("second", second)):
            profile = calculate(birth)
            self.assertEqual(result[label]["working_numbers"], profile.working_numbers)
            for n, count in enumerate(profile.counts, 1):
                self.assertEqual(result[label]["matrix"][str(n)], str(n) * count)
        self.assertEqual(len(result["comparison"]["rows"]), 9)
        for forbidden in ("pair_arcane", "first_full_sum", "second_full_sum", "score", "planet"):
            self.assertNotIn(forbidden, result)
            self.assertNotIn(forbidden, result["first"])

    def test_multistep_reduction_remains_one_day_number(self):
        a = date(1992, 1, 28)
        b = date(1993, 3, 29)
        result = calculate_comparison(a, b)
        self.assertEqual(result["first"]["formula"], "28 → 10 → 1")
        self.assertEqual(result["second"]["formula"], "29 → 11 → 2")
        self.assertEqual(result["pair_key"], "1-2")
        self.assertEqual(result["first"]["number"], 1)
        self.assertEqual(result["second"]["number"], 2)

    def test_all_45_pairs_and_order_symmetry(self):
        # Each unordered key is visited; input order still controls matrix labels.
        pairs = {f"{a}-{b}": {"title": f"Сценарий {a}-{b}"} for a, b in
                 combinations_with_replacement(range(1, 10), 2)}
        for a, b in combinations_with_replacement(range(1, 10), 2):
            one, two = date(1992, 1, a), date(1993, 2, b)
            forward = calculate_comparison(one, two, pairs=pairs)
            reverse = calculate_comparison(two, one, pairs=pairs)
            self.assertEqual(forward["pair_text"], reverse["pair_text"])
            self.assertEqual(forward["pair_key"], f"{a}-{b}")
            self.assertEqual(forward["first"]["matrix"], reverse["second"]["matrix"])


    def test_base_and_maximum_depth_render_without_overflow(self):
        from numerology_pair import render_pair_pdf

        pairs = json.loads((ROOT / "telegram_bot/numerology_bot/portrait_pairs_ru.json").read_text(encoding="utf-8"))
        key = "5-8"
        example = ("Спросите партнёра, как он видит ситуацию. "
                   "Обсудите реальные события вместо догадок о намерениях. " * 7)[:480]
        question = ("Какой конкретный шаг можно сделать вместе, не нарушая чужих границ? " * 4)[:200]
        depth = {key: {"examples": {field: example for field, _ in PAIR_TOPICS}, "questions": [question] * 3}}
        for extras in (None, depth):
            result = calculate_comparison(date(1992, 9, 14), date(1993, 3, 17), pairs=pairs, depth=extras)
            pdf = PdfReader(BytesIO(render_pair_pdf(result)))
            self.assertEqual(len(pdf.pages), 4)
            text = " ".join(" ".join(page.extract_text().split()) for page in pdf.pages)
            self.assertNotIn("14.09.1992", text)
            self.assertNotIn("17.03.1993", text)
            self.assertIn("01/4", text)
            self.assertIn("04/4", text)
            if extras:
                self.assertIn(" ".join(example.split()), text)
                self.assertIn(" ".join(question.split()), text)

    def test_all_published_pairs_render_complete_modern_pdfs(self):
        from numerology_bot.pair_depth import seed_depth
        from numerology_pair import render_pair_pdf

        depth = seed_depth()
        pairs = json.loads((ROOT / "telegram_bot/numerology_bot/portrait_pairs_ru.json").read_text(encoding="utf-8"))
        keys = {f"{a}-{b}" for a, b in combinations_with_replacement(range(1, 10), 2)}
        self.assertEqual(set(pairs), keys)
        self.assertEqual(set(depth), keys)
        for key, pair in sorted(pairs.items()):
            with self.subTest(pair=key):
                a, b = map(int, key.split("-"))
                result = calculate_comparison(date(1992, 1, a), date(1993, 2, b), pairs=pairs, depth=depth)
                reverse = calculate_comparison(date(1993, 2, b), date(1992, 1, a), pairs=pairs, depth=depth)
                self.assertEqual(result["pair_depth"], reverse["pair_depth"])
                pdf = PdfReader(BytesIO(render_pair_pdf(result)))
                self.assertEqual(len(pdf.pages), 4)
                text = " ".join(" ".join(page.extract_text().split()) for page in pdf.pages)
                self.assertIn(" ".join(pair["title"].split()), text)
                for field, _ in PAIR_TOPICS:
                    self.assertIn(" ".join(pair[field].split()), text)
                    self.assertIn(" ".join(depth[key]["examples"][field].split()), text)
                for question in depth[key]["questions"]:
                    self.assertIn(" ".join(question.split()), text)
                self.assertIn("Две матрицы", pdf.pages[3].extract_text())
                for i, page in enumerate(pdf.pages, 1):
                    self.assertIn(f"{i:02d}/4", page.extract_text())
                    # This is the same Modern background used in the main renderer.
                    self.assertIn(b".094118 .129412 .156863 rg", page.get_contents().get_data())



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

        class TestCatalog:
            async def get(self):
                return {"pairs": {"5-5": {
                    "title": "Проверочный комментарий",
                    **{key: f"Текст редактора: {label}." for key, label in PAIR_TOPICS},
                }}}, "neon"

        class TestDepth:
            source = "neon"

            async def get(self):
                return {"5-5": {
                    "examples": {key: f"Пример {label}." for key, label in PAIR_TOPICS},
                    "questions": ["Первый вопрос", "Второй вопрос", "Третий вопрос"],
                }}, self.source

        self.depth = TestDepth()
        self.client = Client(create_app({
            "TESTING": True,
            "DATABASE": self.database,
            "SECRET_KEY": "test-only-" + "s" * 32,
            "PILOT_CODE": "test-only-invite-long",
            "SESSION_COOKIE_SECURE": False,
            "PATTERNS_CATALOG": TestCatalog(),
            "PAIR_DEPTH_CATALOG": self.depth,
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
        self.assertNotIn("Два числа:", self.page.text)
        response = self.client.post("/pair", data=self.data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertEqual(response.headers.get("Referrer-Policy"), "no-referrer")
        self.assertIn("Два числа: <span>5 и 5</span>", response.text)
        self.assertIn("14 → 5", response.text)
        self.assertIn("23 → 5", response.text)
        self.assertIn("Проверочный комментарий", response.text)
        self.assertIn("Редакционная база: Neon", response.text)
        for _, label in PAIR_TOPICS:
            self.assertIn(f"Текст редактора: {label}.", response.text)
            self.assertIn(f"Пример {label}.", response.text)
        self.assertIn("Первый вопрос", response.text)
        for forbidden in ("2015 → 8", "2022 → 6", "Символический аркан пары", "Символическая планета"):
            self.assertNotIn(forbidden, response.text)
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

    def test_source_label_requires_both_pair_publications_from_neon(self):
        self.depth.source = "sqlite"
        response = self.client.post("/pair", data=self.data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("локальная проверенная редакция", response.text)
        self.assertNotIn("Редакционная база: Neon", response.text)

    def test_pdf_contains_same_context_and_matrices_without_full_dates(self):
        response = self.client.post("/pair", data={**self.data, "action": "pdf"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertIn("attachment", response.headers["Content-Disposition"])
        pdf = PdfReader(BytesIO(response.data))
        self.assertEqual(len(pdf.pages), 4)
        content = "\n".join(page.extract_text() for page in pdf.pages)
        self.assertIn("Проверочный комментарий", content)
        self.assertIn("14 → 5", content)
        self.assertIn("23 → 5", content)
        self.assertIn("Две матрицы", content)
        self.assertIn("Первый вопрос", content)
        for _, label in PAIR_TOPICS:
            self.assertIn(f"Пример {label}.", content)
        self.assertNotIn("1992", content)
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM numerology_reading").fetchone()[0], 0)
        missing_consent = self.client.post("/pair", data={**self.data, "action": "pdf", "consent": ""})
        self.assertEqual(missing_consent.status_code, 400)
        self.assertNotEqual(missing_consent.mimetype, "application/pdf")

    def test_real_local_publication_works_through_default_suite(self):
        from werkzeug.test import Client
        from werkzeug.wrappers import Response

        from numerology_suite import create_app

        pairs = json.loads((ROOT / "telegram_bot/numerology_bot/portrait_pairs_ru.json").read_text(encoding="utf-8"))
        database = str(Path(self.temp.name) / "fallback.sqlite")
        client = Client(create_app({
            "TESTING": True,
            "DATABASE": database,
            "SECRET_KEY": "test-only-" + "s" * 32,
            "PILOT_CODE": "test-only-invite-long",
            "SESSION_COOKIE_SECURE": False,
        }), Response)
        page = client.get("/pair")
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
        response = client.post("/pair", data={
            "first_date": "1992-09-14", "second_date": "1993-03-17", "consent": "1", "csrf": csrf,
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(pairs["5-8"]["title"], response.text)
        self.assertIn("локальная проверенная редакция", response.text)
        with sqlite3.connect(database) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM numerology_reading").fetchone()[0], 0)

    def test_invalid_input_consent_and_csrf(self):
        result = self.client.post("/pair", data={**self.data, "consent": ""})
        self.assertEqual(result.status_code, 400)
        self.assertIn("есть согласие человека", result.text)
        invalid = self.client.post("/pair", data={**self.data, "second_date": "2020-02-31"})
        self.assertEqual(invalid.status_code, 400)
        self.assertNotIn("Два числа:", invalid.text)
        bad_csrf = self.client.post("/pair", data={**self.data, "csrf": "invalid"})
        self.assertEqual(bad_csrf.status_code, 400)
        malicious = self.client.post("/pair", data={**self.data, "second_date": "<script>alert(1)</script>"})
        self.assertEqual(malicious.status_code, 400)
        self.assertNotIn("<script>alert(1)</script>", malicious.text)


if __name__ == "__main__":
    unittest.main()
