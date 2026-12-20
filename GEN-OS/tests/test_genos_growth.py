import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

from genos_workspace.__main__ import create_app
from genos_workspace.catalog import Profession, Skill
from genos_workspace.growth import METHODS, build_plan, evidence_key
from genos_workspace.progress import ProgressStore, Snapshot

ROLE = "15-1252.00"
OTHER = "15-1232.00"
PYTHON = "onet:tool:python"
SQL = "onet:tool:structured query language sql"
LISTEN = "onet:skill:2.A.1.b"
UNKNOWN = "onet:skill:skill-without-method"
OCCUPATIONS = {
    ROLE: Profession(ROLE, "Software Developers", "Build software.", (
        Skill(PYTHON, "Python", "tool"), Skill(SQL, "SQL", "tool"), Skill(LISTEN, "Active Listening", "skill"),
        Skill(UNKNOWN, "Other skill", "essential"),
    )),
    OTHER: Profession(OTHER, "Support Specialists", "Help users.", (Skill(LISTEN,"Active Listening","skill"),)),
}


class DemandFixture:
    def detail(self, role, market, since, until):
        if role != "onet:" + ROLE:
            raise ValueError("Unavailable")
        return {"observed_skills":[{"id":PYTHON,"mentions":9},{"id":SQL,"mentions":4}],"vacancies":12}


class GrowthTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProgressStore(Path(tmp.name)/"personal.sqlite3")
        self.app = create_app(OCCUPATIONS, self.store, market=DemandFixture())

    def request(self,path,query="",values=None,cookie="",app=None,origin="http://127.0.0.1:8090"):
        env = {}
        setup_testing_defaults(env)
        data = urlencode(values or {},doseq=True).encode()
        env.update(PATH_INFO=path,QUERY_STRING=query,HTTP_COOKIE=cookie,HTTP_ORIGIN=origin,
                   REQUEST_METHOD="POST" if values is not None else "GET",CONTENT_LENGTH=str(len(data)),
                   CONTENT_TYPE="application/x-www-form-urlencoded")
        env["wsgi.input"] = io.BytesIO(data)
        response = []
        body = b"".join((app or self.app)(env,lambda status,headers:response.append((status,headers)))).decode()
        status, headers = response[0]
        return status, dict(headers),body

    def assessment(self, role=ROLE, skills=(), cookie=""):
        status, headers, _ = self.request("/",values={"role":role,"skill":list(skills),"intent":"save-growth",
                                        "market":"UA","since":"2026-10-01","until":"2026-12-19"},cookie=cookie)
        self.assertEqual(status,"303 See Other")
        self.assertIn("since=2026-10-01",headers["Location"])
        return headers.get("Set-Cookie",cookie).split(";")[0]

    def test_assessment_is_not_assumed_priority_uses_selected_sample(self):
        before = self.request("/growth","role="+ROLE)[2]
        self.assertIn("Без самооценки",before)
        self.assertNotIn("id=\"growth-focus\"",before)
        self.assertEqual(self.request("/growth","role="+ROLE,values={"focus":PYTHON})[0],"409 Conflict")
        form = self.request("/",f"role={ROLE}&from_growth=1&market=UA&since=2026-10-01&until=2026-12-19")[2]
        self.assertIn("Сохранить и вернуться к плану",form)
        self.assertIn('name="since" value="2026-10-01"',form)
        first = self.assessment(skills=(PYTHON,))
        page = self.request("/growth","role="+ROLE,cookie=first)[2]
        self.assertIn("<h2>SQL</h2>",page)
        self.assertIn("4 / 12",page)
        self.assertNotIn("<h2>Python</h2>",page)
        self.assertEqual(self.request("/growth","role="+ROLE,values={"focus":PYTHON},cookie=first)[0],"409 Conflict")
        self.assertIn("<h2>Python</h2>",self.request("/growth","role="+ROLE,cookie=self.assessment())[2])

    def test_practice_history_is_private_portable_by_skill_and_not_a_self_rating(self):
        first = self.assessment()
        self.assertEqual(self.request("/growth",f"role={ROLE}&market=UA&since=2026-10-01&until=2026-12-19",
                                      values={"focus":LISTEN},cookie=first)[0],"303 See Other")
        status, headers, _ = self.request("/growth",cookie=first)
        self.assertEqual(status,"303 See Other")
        self.assertIn("since=2026-10-01",headers["Location"])
        self.assertEqual(self.request("/growth","role="+ROLE,values={"skill":PYTHON,"result":"Wrong skill"},
                                      cookie=first)[0],"409 Conflict")
        for text in ("Сначала выслушал уточнение", "<личный пример> сопоставил с первым пересказом"):
            self.assertEqual(self.request("/growth","role="+ROLE,values={"skill":LISTEN,"result":text},
                                          cookie=first)[0],"303 See Other")
        page = self.request("/growth","role="+ROLE,cookie=first)[2]
        self.assertIn("Первая запись",page)
        self.assertIn("Последняя запись",page)
        self.assertIn("&lt;личный пример&gt;",page)
        self.assertNotIn("<личный пример>",page)
        self.assertEqual(self.store.history(first.split("=")[-1],ROLE)[-1].skills,())
        self.assertNotIn("пересказом",self.request("/growth","role="+ROLE,cookie=self.assessment())[2])
        self.assessment(OTHER,cookie=first)
        self.request("/growth","role="+OTHER,values={"focus":LISTEN},cookie=first)
        self.assertIn("пересказом",self.request("/growth","role="+OTHER,cookie=first)[2])
        self.assessment(OTHER,skills=(LISTEN,),cookie=first)
        checked = self.request("/growth","role="+OTHER,cookie=first)[2]
        self.assertIn("Все навыки отмечены",checked)
        self.assertIn("пересказом",checked)
        self.assertEqual(len(self.store.attempts(first.split("=")[-1],evidence_key(LISTEN))),2)

    def test_fallback_and_languages(self):
        first = self.assessment()
        self.request("/growth","role="+ROLE,values={"focus":UNKNOWN},cookie=first)
        page = self.request("/growth","role="+ROLE+"&lang=uk",cookie=first)[2]
        self.assertIn("Мій план розвитку",page)
        self.assertIn("ще немає перевіреного",page)
        self.assertNotIn("docs.python.org",page)
        self.assertEqual(self.request("/growth","role=foo",cookie=first)[0],"404 Not Found")
        self.assertEqual(self.request("/growth","role="+ROLE,values={"other":"X"},cookie=first)[0],"400 Bad Request")

    def test_graph_is_recomputed_and_keeps_mode_and_focus(self):
        first = self.assessment()
        without = self.request("/growth",f"role={ROLE}&market=UA&vector=practice",cookie=first)[2]
        self.assertIn('id="vector-baseline"',without)
        self.assertIn('id="vector-hard-1"',without)
        self.assertIn('id="vector-soft-1"',without)
        self.assertIn('id="vector-practice-1"',without)
        self.assertIn('id="vector-target"',without)
        self.assertIn('vector=practice#skill-vector" aria-current="true"',without)
        status, headers, _ = self.request("/growth",f"role={ROLE}&market=UA&vector=practice",
                                          values={"focus":LISTEN},cookie=first)
        self.assertEqual(status,"303 See Other")
        self.assertIn("vector=practice",headers["Location"])
        focused = self.request("/growth",f"role={ROLE}&market=UA&vector=practice&lang=uk",cookie=first)[2]
        self.assertIn("Вектор розвитку",focused)
        self.assertIn("Поточний фокус",focused)
        self.assertIn('vector=practice&amp;lang=en',focused)
        marked = self.assessment(skills=(LISTEN,),cookie=first)
        changed = self.request("/growth",f"role={ROLE}&market=UA&vector=practice",cookie=marked)[2]
        self.assertNotIn('id="vector-soft-1"',changed)
        self.assertNotIn('id="vector-practice-1"',changed)

    def test_spatial_board_projects_same_nodes_and_keeps_focus_on_board(self):
        first = self.assessment()
        query = f"role={ROLE}&market=UA&vector=practice"
        page = self.request("/growth",query,cookie=first)[2]
        self.assertIn('id="vector-board"',page)
        self.assertIn('class="board-mini"',page)
        self.assertIn('data-node="hard-1"',page)
        self.assertIn('data-node="practice-1"',page)
        self.assertIn('data-node="target"',page)
        self.assertIn('class="vector-wire is-current"',page)
        self.assertIn('class="vector-wire" viewBox=',page)
        status, headers, _ = self.request("/growth",query,values={"focus":PYTHON,"board":"1"},cookie=first)
        self.assertEqual(status,"303 See Other")
        self.assertTrue(headers["Location"].endswith("#vector-board"))
        inline_status, inline_headers, _ = self.request(
            "/growth", query, values={"focus": PYTHON, "board": "inline"}, cookie=first,
        )
        self.assertEqual(inline_status, "303 See Other")
        self.assertTrue(inline_headers["Location"].endswith("#skill-vector"))
        self.assertIn('class="board-inline"',page)
        self.assertIn('class="board-body"',page)
        self.assertIn('board-card hard is-current is-focused',self.request("/growth",query,cookie=first)[2])
        self.assertEqual(self.request("/growth",query,values={"focus":PYTHON,"board":"2"},cookie=first)[0],
                         "400 Bad Request")

    def test_account_focus_follows_login_and_requires_same_origin(self):
        from genos_workspace.accounts import Accounts

        origin = "http://127.0.0.1:8090"
        auth = Accounts(self.store, origin)
        key = auth.issue("owner")
        app = create_app(OCCUPATIONS, self.store, account_origin=origin)
        def sign_in(login, access):
            return self.request("/account", values={"login":login,"key":access}, app=app)[1]["Set-Cookie"].split(";")[0]
        one, two = sign_in("owner",key), sign_in("owner",key)
        other = sign_in("other",auth.issue("other"))
        self.request("/", values={"role":ROLE,"intent":"save-growth"}, cookie=one, app=app)
        self.assertEqual(self.request("/growth","role="+ROLE,values={"focus":PYTHON},
                                      cookie=one,app=app,origin="https://unrelated.example")[0],"403 Forbidden")
        self.assertEqual(self.request("/growth","role="+ROLE,values={"focus":PYTHON},cookie=one,app=app)[0],"303 See Other")
        self.request("/growth","role="+ROLE,values={"skill":PYTHON,"result":"Личный результат практики"},cookie=one,app=app)
        self.assertIn("Личный результат практики",self.request("/growth","role="+ROLE,cookie=two,app=app)[2])
        self.assertNotIn("Личный результат практики",self.request("/growth","role="+ROLE,cookie=other,app=app)[2])

    def test_bindings_reused_without_assuming_taxonomy_identity(self):
        self.assertIs(METHODS[PYTHON],METHODS["esco:skill:ccd0a1d9-afda-43d9-b901-96344886e14d"])
        # The editorial material can be reused; an ESCO self-assessment must not mark O*NET as known.
        plan = build_plan(OCCUPATIONS[ROLE],(Snapshot(ROLE,"2026-12-19",
                          ("esco:skill:ccd0a1d9-afda-43d9-b901-96344886e14d",)),))
        self.assertIn(PYTHON,{s.key for s in plan.missing})
