"""Regression for the original two calculations without external IO."""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / part) for part in ("development_portal", "numerology_project", "telegram_bot")]

from content import ARCHETYPES
from mind_logic import NODES_INFO
from numerology_bot.engine import calculate
from numerology_portrait import make_legacy_projection, portrait


class PortraitTests(unittest.TestCase):
    def test_two_original_methods_and_unmodified_text(self):
        birth = date(1992, 9, 14)
        view = portrait(birth, make_legacy_projection(birth))
        self.assertEqual([method["number"] for method in view["methods"]], ["8", "5"])
        self.assertEqual(view["methods"][0]["steps"], (2015, 8))
        self.assertEqual(view["methods"][1]["steps"], (14, 5))
        self.assertEqual(view["methods"][0]["text"], ARCHETYPES["8"]["full_text"].strip())
        self.assertEqual(view["methods"][1]["text"], ARCHETYPES["5"]["full_text"].strip())
        for item in view["digits"]:
            self.assertEqual(item["variants"][0]["text"], NODES_INFO[item["key"]]["low"])
        self.assertEqual(tuple(item["count"] for item in view["digits"]), calculate(birth).counts)

    def test_all_days_across_century_boundaries(self):
        current = date(1899, 12, 31)
        for _ in range((date(2028, 3, 1) - current).days):
            current += timedelta(days=1)
            projection = make_legacy_projection(current)
            result = portrait(current, projection)
            self.assertTrue(result["same_matrix"])
            self.assertEqual(len(result["digits"]), 9)
            self.assertEqual(result["methods"][1]["number"], str(calculate(current).archetype))

    def test_invalid_result_rejected(self):
        birth = date(1992, 9, 14)
        result = make_legacy_projection(birth)
        result["number"] = "0"
        with self.assertRaises(ValueError):
            portrait(birth, result)
        result = make_legacy_projection(birth)
        result["matrix"]["1"] = "abc"
        with self.assertRaises(ValueError):
            portrait(birth, result)

if __name__ == "__main__":
    unittest.main()
