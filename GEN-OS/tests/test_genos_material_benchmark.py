"""Small fixed coverage probe, not a production quality estimate.

Requirements are editorial paraphrases of O*NET 30.3 Task Statements (IDs below),
not live vacancy excerpts. Judgments were specified against the existing catalogue
before running retrieval. Nothing in this evaluation is used to train the finder.
O*NET 30.3 from the U.S. Department of Labor: https://www.onetcenter.org/database.html
"""

import unittest

from genos_workspace import material_finder
from genos_workspace.catalog import load_catalog

# role | task id | short adapted requirement | acceptable resource IDs (none = catalogue gap)
CASES = (
    ("13-2011.00", "21516", "Reconcile discrepancies between accounting records", {"openlearn-bookkeeping"}),
    ("13-2011.00", "21515", "Post adjusting journal entries", {"openlearn-bookkeeping"}),
    ("13-2011.00", "21519", "Forecast income and operating expenses", set()),
    ("13-2011.00", "21522", "Estimate tax owed on an investment portfolio", set()),
    ("27-1024.00", "23970", "Check print-ready PDF files before sending to print", {"adobe-preflight"}),
    ("27-1024.00", "23971", "Research the audience for a design project", set()),
    ("27-1024.00", "306", "Develop a company logo and a page layout", set()),
    ("27-1024.00", "313", "Produce animated graphics for TV news", set()),
    ("53-7065.00", "23878", "Count received inventory and record quantities in a spreadsheet", {"ms-excel-countif"}),
    ("53-7065.00", "23873", "Match stock item codes and quantities against an order", {"ms-excel-countif"}),
    ("53-7065.00", "23899", "Operate a forklift to move stock", set()),
    ("53-7065.00", "23884", "Print and attach identification labels to inventory", set()),
    ("49-3023.00", "23540", "Trace a vehicle electrical circuit and find an open connection",
     {"fluke-auto-glossary", "fluke-auto-voltage-drop", "openstax-series-circuits"}),
    ("49-3023.00", "23535", "Use a car wiring diagram to plan electrical diagnosis",
     {"fluke-auto-glossary", "fluke-auto-voltage-drop"}),
    ("49-3023.00", "23525", "Inspect and replace brake components", set()),
    ("49-3023.00", "23537", "Align steering components and balance wheels", set()),
    ("19-4021.00", "3749", "Log observations and test data during an experiment", set()),
    ("19-4021.00", "3747", "Interpret experimental data before writing a research report", set()),
    ("19-4021.00", "3742", "Set up and calibrate laboratory equipment", set()),
    ("19-4021.00", "3739", "Prepare biological specimens for examination", set()),
)


def evaluate():
    roles = load_catalog()
    index = material_finder.default_index()
    for role, task, phrase, gold in CASES:
        got = [item.entry.key for item in index.search(phrase, roles[role].title)]
        yield role, task, bool(gold), bool(set(got) & gold), bool(got), got


class MaterialBenchmarkTest(unittest.TestCase):
    def test_probe_includes_hits_and_identifiable_gaps_with_no_per_role_index(self):
        results = list(evaluate())
        self.assertEqual(len(results), 20)
        self.assertEqual(len({row[0] for row in results}), 5)
        self.assertGreater(sum(row[3] for row in results), 0)
        self.assertGreater(sum(not row[2] and not row[4] for row in results), 0)


if __name__ == "__main__":
    for row in evaluate():
        print(*row, sep="\t")
