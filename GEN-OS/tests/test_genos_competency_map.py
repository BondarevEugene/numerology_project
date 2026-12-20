import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode, urlsplit
from wsgiref.util import setup_testing_defaults

from genos_workspace import accounts, competency_map as cm, requirement_match as rm
from genos_workspace.__main__ import create_app
from genos_workspace.catalog import ARCHIVE, load_catalog
from genos_workspace.progress import ProgressStore
from genos_workspace.reference import rebuild
from genos_workspace.market import Taxonomy

WAREHOUSE = "53-7065.00"
MONITOR = "onet:skill:2.A.2.d"
ORIGIN = "http://127.0.0.1:8090"


class MapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog(ARCHIVE)
        folder = cls.enterClassContext(TemporaryDirectory())
        path = Path(folder) / "reference.sqlite3"
        rebuild(path)
        cls.matcher = rm.Matcher(Taxonomy(path), rm.aliases(cm.ROOT / "requirement_aliases.json"))

    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory()))
        self.store = ProgressStore(self.path / "progress.sqlite3")
        self.app = create_app(self.catalog, self.store)

    def request(self, address, form=None, cookie=""):
        u = urlsplit(address)
        payload = urlencode(form or {}, doseq=True).encode()
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=u.path, QUERY_STRING=u.query, HTTP_ORIGIN=ORIGIN,
                   HTTP_COOKIE=cookie, REQUEST_METHOD="GET" if form is None else "POST",
                   CONTENT_LENGTH=str(len(payload)), CONTENT_TYPE="application/x-www-form-urlencoded")
        env["wsgi.input"] = io.BytesIO(payload)
        reply = []
        body = b"".join(self.app(env, lambda status, headers: reply.append((status,headers)))).decode()
        return (*reply[0],body)

    def test_fixture_edges_match_real_source_ids_and_form_a_branch(self):
        for role, row in cm.DATA.items():
            with self.subTest(role=role):
                for rid, expected in row["reviewed"].items():
                    requirement = cm.EXAMPLES[rid]
                    _, candidates = self.matcher.match(requirement["role"],requirement["area"],requirement["text"])
                    self.assertTrue(expected.keys() <= {c.skill for c,_ in candidates})
                page = self.request(cm.link(role))[2]
                self.assertIn("Учебные примеры", page)
                self.assertIn("Что искать",page)
                self.assertIn("/work-practice?case=",self.request(cm.link(role,"practice"))[2])
        nodes, edges = cm.build(WAREHOUSE,{s.key:s for s in self.catalog[WAREHOUSE].skills})
        self.assertEqual(sum(n.kind=="requirement" for n in nodes.values()),2)
        self.assertEqual(sum(n.kind=="skill" for n in nodes.values()),3)
        self.assertGreaterEqual(sum(e.start=="competency" for e in edges),3)

    def test_node_selection_language_links_and_self_assessment(self):
        status, _, view = self.request(cm.link(WAREHOUSE, "requirement:r02") + "&lang=uk")
        self.assertEqual(status,"200 OK")
        self.assertIn("Чому вузли пов’язані",view)
        self.assertIn("Перевірка розбіжностей",view)
        self.assertIn("не чинна вакансія",view)
        self.assertIn("Спочатку збережи самооцінку",view)
        status, headers, _ = self.request("/",{"role":WAREHOUSE,"intent":"save","skill":MONITOR})
        self.assertEqual(status,"303 See Other")
        cookie = next(v.split(";")[0] for k,v in headers if k=="Set-Cookie")
        page = self.request(cm.link(WAREHOUSE),cookie=cookie)[2]
        self.assertIn("<strong>2</strong> / 3",page)
        self.assertIn("Начать с рабочей сверки",page)
        self.assertIn(cm.link(WAREHOUSE),self.request("/growth?role="+WAREHOUSE,cookie=cookie)[2])
        self.assertEqual(self.request(cm.link(WAREHOUSE,"unknown"))[0],"404 Not Found")

    def test_shared_canonical_skill_opens_second_profession(self):
        skill = "onet:skill:2.A.2.a"
        account = "13-2011.00"
        design = "27-1024.00"
        _,_,page = self.request(cm.link(account,skill))
        self.assertIn("Тот же навык в другой профессии",page)
        from html import escape
        self.assertIn(escape(cm.link(design,skill))+"#map-inspector",page)
        self.assertEqual(self.request(cm.link(design,skill))[0],"200 OK")

    def test_only_eligible_approved_candidates_can_display_behind_login(self):
        rows = [rm.Requirement("r1","sample-job","authorized-test",f"onet:{WAREHOUSE}","warehouse-control",
                               "Контроль остатков","required")]
        snapshot = self.path/"requirements.db"
        rm.build(snapshot,self.matcher,rows)
        decision = self.path/"review.json"
        def confirm(sid, allowed=True):
            decision.write_text(json.dumps(dict(allow_internal_display=allowed,
                requirements={"r1":{sid:"Подтверждена проверка расхождений."}})),encoding="utf-8")
        confirm("onet:tool:python")
        with self.assertRaises(ValueError):
            cm.load_approved(snapshot,decision)
        confirm(MONITOR,False)
        with self.assertRaises(ValueError):
            cm.load_approved(snapshot,decision)
        confirm(MONITOR)
        approved = cm.load_approved(snapshot,decision)
        with self.assertRaises(ValueError):
            create_app(self.catalog,self.store,competency_evidence=approved)
        self.app = create_app(self.catalog,self.store,account_origin=ORIGIN,closed=True,competency_evidence=approved)
        address = cm.link(WAREHOUSE,"requirement:r1")
        status, _, body = self.request(address)
        self.assertEqual(status,"303 See Other")
        self.assertNotIn("Контроль остатков",body)
        key = accounts.Accounts(self.store,ORIGIN).issue("reviewer")
        _, headers, _ = self.request("/account",{"login":"reviewer","key":key})
        cookie = next(v.split(";")[0] for k,v in headers if k=="Set-Cookie" and v.startswith("genos_session="))
        _, _, page = self.request(address,cookie=cookie)
        self.assertIn("Контроль остатков",page)
        self.assertIn("разрешённой выгрузки",page)
        self.assertNotIn("Перевірка розбіжностей",page)
