"""Fixed multilingual probes for matching locally stored, verified material."""
import unittest

from genos_workspace import material_finder as finder
from test_genos_material_precision import FRESH_QUERIES, measure, summary


# New probes were defined before running either implementation. These are
# constructed examples, not a representative sample of user queries.
PROBES = (
    ("Match the transactions against the statement from the bank", "", {"openstax-bank-reconciliation"}),
    ("Потрібно зіставити платежі з випискою банку", "", {"openstax-bank-reconciliation"}),
    ("Привести в порядок проводки по итогам периода", "", {"openstax-adjusting-entries"}),
    ("Book an end-of-period adjustment in the general ledger", "", {"openstax-adjusting-entries"}),
    ("Сделать файл PDF пригодным для типографии", "", {"adobe-preflight"}),
    ("Make a press-ready PDF for the printer", "", {"adobe-preflight"}),
    ("Зʼясувати, скільки разів код трапляється у стовпці Google Sheets", "", set()),
    ("Сколько раз один код встречается в Excel?", "", {"ms-excel-countif"}),
    ("Embed the image assets in a .blend project", "", {"blender-packed"}),
    ("Розібратись, як виникає нервовий імпульс", "", {"openstax-action-potential"}),
    ("What triggers a spike in a neuron?", "", {"openstax-action-potential"}),
    ("Написати листа постачальнику", "", {"openlearn-written"}),
    ("Restate what the other person said to check I understood", "", {"openlearn-listening"}),
    ("Визначити де у тексті факти, а де оцінки", "", {"openlearn-fact"}),
    ("Порівняти послідовне і паралельне з’єднання", "", {"openstax-series-circuits"}),
    ("Перевірити PDF для друку на віруси", "", set()),
    ("Сколько раз было списание по банковской выписке в Excel?", "", set()),
    ("Explain the cardiac action potential and the ECG spike", "", set()),
    ("Не хочу готувати PDF для друку; треба стиснути зображення", "", set()),
    ("Bank statement. Match the colors in a painting", "", set()),
    ("Make a PDF with a list of suppliers", "Типография", set()),
    ("Identify parts for a brake line replacement", "Automotive", set()),
)


class MaterialParaphrasesTest(unittest.TestCase):
    def test_new_probes_improve_coverage_without_irrelevant_cards(self):
        index = finder.default_index()
        comparisons = summary(measure(index, PROBES))
        self.assertGreaterEqual(comparisons["hit_at_3"], 10, comparisons)
        self.assertEqual(comparisons["irrelevant"], 0, comparisons)
        frozen = summary(measure(index, FRESH_QUERIES))
        self.assertGreaterEqual(frozen["hit_at_3"], 7, frozen)
        self.assertEqual(frozen["irrelevant"], 0, frozen)
