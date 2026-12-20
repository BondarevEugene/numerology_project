import io
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from urllib.parse import urlsplit
from wsgiref.util import setup_testing_defaults

from genos_workspace import learning
from genos_workspace.__main__ import create_app
from genos_workspace.catalog import ARCHIVE, load_catalog
from genos_workspace.competency_map import build
from genos_workspace.progress import ProgressStore


class LearningTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog(ARCHIVE)
        folder = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.store = ProgressStore(folder / "progress.sqlite3")

    def request(self, address, *, app=None, method="GET"):
        parts = urlsplit(address)
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=parts.path, QUERY_STRING=parts.query,
                   REQUEST_METHOD=method, HTTP_ORIGIN="http://localhost",
                   **{"wsgi.input": io.BytesIO()})
        captured = []
        app = app or create_app(self.catalog, self.store)
        html = b"".join(app(env, lambda status, headers: captured.append((status, headers)))).decode()
        return (*captured[0], html)

    def test_filtered_entry_exposes_true_language_and_keeps_filter_on_locale_switch(self):
        status, _, page = self.request("/learning?topic=mind&lang=uk")
        self.assertEqual(status, "200 OK")
        self.assertIn("Критичне мислення в українському контексті", page)
        self.assertIn("Українською", page)
        self.assertIn("/learning?topic=mind&amp;lang=en", page)
        self.assertNotIn("Активне слухання: відео в уроці", page)
        english = self.request("/learning?topic=mind&lang=en")[2]
        self.assertIn('hreflang="uk"', english)
        self.assertIn("In Ukrainian", english)

    def test_library_denies_bad_filters_and_preserves_closed_pilot_gate(self):
        self.assertEqual(self.request("/learning?topic=unknown")[0], "400 Bad Request")
        self.assertEqual(self.request("/learning?topic=mind&topic=body")[0], "400 Bad Request")
        self.assertEqual(self.request("/learning", method="POST")[0], "405 Method Not Allowed")
        closed = create_app(self.catalog, self.store, account_origin="http://localhost", closed=True)
        status, headers, _ = self.request("/learning", app=closed)
        self.assertEqual(status, "303 See Other")
        self.assertTrue(dict(headers)["Location"].startswith("/account?"))

    def test_shared_material_appears_in_distinct_role_graphs_without_progress_write(self):
        for code in ("53-7065.00", "27-1024.00", "13-2011.00"):
            role = self.catalog[code]
            nodes, edges = build(code, {s.key: s for s in role.skills})
            found = [node for node in nodes.values() if node.title == "Факт или мнение?"]
            self.assertEqual(len(found), 1)
            self.assertTrue(any(edge.end == found[0].key for edge in edges))
        self.request("/learning?topic=body")
        self.assertEqual(self.store.attempts("sample"), ())

    def test_all_formats_use_external_links(self):
        page = self.request("/learning?lang=en")[2]
        self.assertEqual(page.count('class="gl-card"'), len(learning.LIBRARY))
        self.assertEqual(page.count('rel="noopener noreferrer"'), len(learning.LIBRARY))
        self.assertEqual({d for d, _ in learning.LIBRARY.values()}, {"mind", "people", "body"})
