import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode, urlsplit
from wsgiref.util import setup_testing_defaults

from genos_workspace import work_practice as wp
from genos_workspace.__main__ import create_app
from genos_workspace.progress import ProgressStore
from genos_workspace.reference import Reference, rebuild


class WorkPracticeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = cls.enterClassContext(TemporaryDirectory())
        path = Path(folder) / "reference.sqlite3"
        rebuild(path)
        cls.ref = Reference(path)
        cls.catalog = cls.ref.onet_catalog()

    def setUp(self):
        tmp = self.enterContext(TemporaryDirectory())
        self.store = ProgressStore(Path(tmp) / "progress.db")
        self.app = create_app(self.catalog, store=self.store, reference=self.ref)

    def request(self, address, form=None, cookie=""):
        u = urlsplit(address)
        payload = urlencode(form or {}, doseq=True).encode()
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=u.path, QUERY_STRING=u.query,
                   HTTP_COOKIE=cookie, REQUEST_METHOD="GET" if form is None else "POST",
                   CONTENT_LENGTH=str(len(payload)), CONTENT_TYPE="application/x-www-form-urlencoded")
        env["wsgi.input"] = io.BytesIO(payload)
        response = []
        body = b"".join(self.app(env, lambda status, headers: response.append((status, dict(headers))))).decode()
        return (*response[0], body)

    def test_real_archive_coverage_and_three_bindings(self):
        count, classified, types = self.ref.activity_coverage()
        self.assertEqual((count, classified, types), (18796, 18796, 41))
        self.assertEqual(set(self.ref.activity_index[1].values()), set(wp.LABELS))
        for key, case in wp.CASES.items():
            with self.subTest(key=key):
                self.assertIn(case.skill, {s.key for s in self.catalog[case.role].skills})
                rows = self.ref.tasks(case.role, limit=200)
                index = next(i for i, r in enumerate(rows) if r["Task ID"] == case.task)
                code, _, page = self.request(f"/tasks?role={case.role}&offset={index // 20 * 20}&lang=uk")
                self.assertEqual(code, "200 OK")
                self.assertIn(wp.link(key), page)
                self.assertIn("Види роботи за O*NET", page)
                self.assertTrue(self.ref.task_activity_codes(case.role)[case.role, case.task])
        self.assertNotIn("/work-practice?case=", self.request("/tasks?role=11-1011.00")[2])

    def test_wrong_then_correct_attempt_for_three_occupations(self):
        evidence = "Повторно проверю спорную строку и отправлю расхождение владельцу реестра."
        for key, case in wp.CASES.items():
            with self.subTest(key=key):
                url = wp.link(key)
                status, _, body = self.request(url)
                self.assertEqual(status, "200 OK")
                self.assertNotIn("work-result", body.split("</style>", 1)[1])
                status, headers, body = self.request(url, {"row": [], "action": evidence})
                self.assertEqual(status, "422 Unprocessable Entity")
                self.assertNotIn("Set-Cookie", headers)
                self.assertIn("Не все строки сверены верно", body)
                status, headers, _ = self.request(url, {"row": sorted(case.discrepancies), "action": evidence})
                self.assertEqual(status, "303 See Other")
                self.assertEqual(headers["Location"], url + "#work-result")
                cookie = headers["Set-Cookie"].split(";")[0]
                self.assertNotIn(evidence, self.request(url)[2])
                self.assertIn(evidence, self.request(url, cookie=cookie)[2])
                self.assertIn(url, self.request("/history", cookie=cookie)[2])
                self.assertNotIn("value=\"checked\"", body)
                hidden = self.request(url + "&attempt=1")[0]
                self.assertEqual(hidden, "404 Not Found")
                self.assertEqual(self.request(url, {"row": ["outside"], "action": evidence})[0], "400 Bad Request")

    def test_learning_material_matches_selected_gap_not_existing_skill(self):
        for key, case in wp.CASES.items():
            role = case.role
            _, headers, _ = self.request("/", {"role": role, "intent": "save"})
            cookie = headers["Set-Cookie"].split(";")[0]
            self.assertEqual(self.request("/growth?role=" + role, {"focus": case.skill}, cookie)[0], "303 See Other")
            _, _, result = self.request("/growth?role=" + role + "&lang=en", cookie=cookie)
            self.assertIn("Resources for this skill", result)
            self.assertIn(wp.link(key), result)
            self.assertIn(wp.learning.RECOMMENDATIONS[key][0].resource.provider, result)
            self.request("/", {"role": role, "intent": "save", "skill": case.skill}, cookie)
            self.assertNotIn(wp.link(key), self.request("/growth?role=" + role, cookie=cookie)[2])
