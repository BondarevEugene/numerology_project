"""Contextual precision probes, not an estimate of real traffic."""
import unittest

from genos_workspace import material_finder as finder

# Gold labels prepared before running either ranker. Queries are not loaded as search data.
HOLDOUT = (
    ("Сверить остаток с банковской выпиской", "", {"openstax-bank-reconciliation"}),
    ("Як провести коригувальні проводки в обліку?", "", {"openstax-adjusting-entries"}),
    ("Проверить PDF перед печатью", "", {"adobe-preflight"}),
    ("Проверить расхождения PDF и Excel при сверке банковской выписки", "",
     {"openstax-bank-reconciliation"}),
    ("Порахувати збіги значень у стовпці Excel", "", {"ms-excel-countif"}),
    ("Trace a car wiring diagram to troubleshoot a lamp circuit", "",
     {"fluke-auto-glossary", "fluke-auto-voltage-drop"}),
    ("Diagnose voltage drop in a vehicle ground circuit", "Automotive mechanics", {"fluke-auto-voltage-drop"}),
    ("Identify phases on a neuron action potential trace", "", {"openstax-action-potential", "mit-neuro-recitations", "mit-neuro-problems"}),
    ("Знайти деполяризацію на графіку потенціалу дії", "",
     {"openstax-action-potential", "mit-neuro-recitations", "mit-neuro-problems"}),
    ("Упаковать текстуры в файл Blender", "", {"blender-packed"}),
    ("Write a reproducible bug report for the development team", "", {"mozilla-report"}),
    ("Practice active listening in a disagreement", "", {"openlearn-listening", "openstax-listening"}),
    ("Проверка расхождений", "", set()),
    ("Проверить PDF на вирусы", "Полиграфия", set()),
    ("Провести оплату счета в Excel", "Бухгалтерия", set()),
    ("Ремонт тормозов по электросхеме", "Автомеханика", set()),
    ("Excel для задачи не требуется; подсчитать совпадения в Excel", "", set()),
    ("Compile compound inventory and calibrate laboratory equipment", "Laboratory technicians", set()),
)


def measure(index, cases=HOLDOUT):
    return [(q, bool(gold), tuple(v.entry.key for v in index.search(q, c)), gold) for q, c, gold in cases]


def summary(rows):
    return {
        "hit_at_3": sum(bool(gold.intersection(found)) for _, _, found, gold in rows),
        "answerable": sum(bool(gold) for _, _, _, gold in rows),
        "irrelevant": sum(len(set(found) - gold) for _, _, found, gold in rows),
        "total_returned": sum(len(found) for _, _, found, _ in rows),
        "gaps_correct": sum(not found and not gold for _, _, found, gold in rows),
        "expected_gaps": sum(not gold for _, _, _, gold in rows),
    }


class MaterialPrecisionTest(unittest.TestCase):
    def test_known_ambiguities_and_decoy_terms_do_not_leak_into_results(self):
        result = summary(measure(finder.default_index()))
        self.assertGreaterEqual(result["hit_at_3"], 10)
        self.assertEqual(result["irrelevant"], 0)
        self.assertEqual(result["gaps_correct"], result["expected_gaps"])

    def test_cross_checks_use_whole_phrases_and_never_match_short_wildcards(self):
        with self.assertRaises(ValueError):
            finder._rule({"actions": ["a*"], "targets": ["pdf"], "exclude": [], "context": []})
        with self.assertRaises(ValueError):
            finder._rule({"actions": [], "targets": ["pdf"], "exclude": [], "context": []})
        rule = finder._rule({"actions": ["writ*"], "targets": ["bug report"], "exclude": [], "context": []})
        self.assertFalse(finder._span(("info", "debug", "report"), rule.targets))
        self.assertEqual(finder._span(("write", "a", "bug", "report"), rule.targets), ("bug", "report"))

# Added after freezing the rules. Do not adapt the rules to this comparison set.
FRESH_QUERIES = (
    ("В банковской выписке сумма не совпадает с учётной системой: сопоставить операции.", "",
     {"openstax-bank-reconciliation"}),
    ("Post a period-end adjustment in the ledger", "Accounting", {"openstax-adjusting-entries"}),
    ("Як підготувати PDF для друку?", "", {"adobe-preflight"}),
    ("Count the occurrences of each stock code in a spreadsheet", "Warehouse", {"ms-excel-countif"}),
    ("How do neurons generate an action potential?", "", {"openstax-action-potential"}),
    ("Package a Blender scene with its external textures", "", {"blender-packed"}),
    ("Write a clear work email to a manager", "", {"openlearn-written"}),
    ("Compare a series circuit with a parallel circuit", "", {"openstax-series-circuits"}),
    ("Check that invoice dates in a PDF are correct", "", set()),
    ("Calibrate a lab spectrophotometer for an experiment", "", set()),
    ("Compare repair estimates for a brake job", "Automotive mechanics", set()),
    ("Очистити від вірусів документ PDF", "", set()),
)


if __name__ == "__main__":
    index = finder.default_index()
    for label, cases in (("diagnostic", HOLDOUT), ("frozen", FRESH_QUERIES)):
        data = measure(index, cases)
        for q, _, found, gold in data:
            print(q, " → ", found, "EXPECTED ", sorted(gold))
        print(label, summary(data))
