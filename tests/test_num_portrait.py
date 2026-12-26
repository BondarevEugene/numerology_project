"""Regression for the birth-day calculation without external IO."""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / part) for part in ("development_portal", "numerology_project", "telegram_bot")]

from content import ARCHETYPES
from mind_logic import NODES_INFO
from numerology_bot.engine import calculate
from numerology_portrait import portrait


class PortraitTests(unittest.TestCase):
    def test_day_method_and_unmodified_text(self):
        birth = date(1992, 9, 14)
        view = portrait(birth)
        self.assertEqual(view["number"], "5")
        self.assertEqual(view["steps"], (14, 5))
        self.assertEqual(view["original"], ARCHETYPES["5"]["full_text"].strip())
        for item in view["digits"]:
            self.assertEqual(item["variants"][0]["text"], NODES_INFO[item["key"]]["low"])
        self.assertEqual(tuple(item["count"] for item in view["digits"]), calculate(birth).counts)

    def test_all_days_across_century_boundaries(self):
        current = date(1899, 12, 31)
        for _ in range((date(2028, 3, 1) - current).days):
            current += timedelta(days=1)
            result = portrait(current)
            self.assertEqual(len(result["digits"]), 9)
            self.assertEqual(result["number"], str(calculate(current).archetype))

if __name__ == "__main__":
    unittest.main()
