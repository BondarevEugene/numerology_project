"""Shared career edges, assessment semantics and idempotent practice medals."""
from collections import Counter
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

from genos_workspace.__main__ import create_app
from genos_workspace.catalog import Profession, Skill
from genos_workspace.possibilities import BADGE, LEVEL, PIN, build, display_keys
from genos_workspace.progress import ProgressStore

SQL = "onet:tool:structured query language sql"
ALT_SQL = "onet:tool:structure query language sql"
PYTHON = "onet:tool:python"
EXCEL = "onet:tool:microsoft excel"
LISTEN = "onet:skill:2.A.1.b"
LABELS = {SQL:"SQL", ALT_SQL:"Structured Query Language", PYTHON:"Python", EXCEL:"Excel", LISTEN:"Active Listening"}


def role(key, title, skills):
    return Profession(key, title, "", tuple(Skill(s,LABELS.get(s,s),"software") for s in skills))


ROLES = {r.key:r for r in (
    role("a","Reporting analyst",[SQL,PYTHON,EXCEL,LISTEN]),
    role("b","BI analyst",[SQL,EXCEL,LISTEN,"dashboards"]),
    role("c","Database analyst",[SQL,PYTHON,ALT_SQL,"relational algebra"]),
    role("d","Office analyst",[EXCEL,LISTEN,"writing"]),
    role("z","Unrelated",[ALT_SQL,"ceramics"]),
)}


class PossibilitiesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ProgressStore(Path(self.tmp.name) / "progress.sqlite3")
        self.app = create_app(ROLES,self.store)

    def request(self,path="/opportunities",query="role=a",data=None,token=None):
        env={}
        setup_testing_defaults(env)
        body=urlencode(data or {}).encode()
        env.update(PATH_INFO=path, QUERY_STRING=query,
                   REQUEST_METHOD="POST" if data is not None else "GET",
                   CONTENT_LENGTH=str(len(body)))
        # COOKIE is the production name; deriving it keeps this fixture focused on behaviour.
        from genos_workspace.progress import COOKIE
        env["HTTP_COOKIE"] = f"{COOKIE}={token}" if token else ""
        env["wsgi.input"]=BytesIO(body)
        response=[]
        html=b"".join(self.app(env,lambda status, headers: response.append((status,dict(headers))))).decode()
        return *response[0],html

    def test_tiers_exact_ids_one_vertex_multiple_edges(self):
        branches=build(ROLES["a"],ROLES,{SQL,PYTHON},{SQL})
        self.assertNotIn("z",{branch.profession.key for branch in branches})
        self.assertEqual({b.profession.key for b in branches},{"a","b","c","d"})
        self.assertEqual(dict((s.key,t) for s,t in branches[0].entries)[SQL],"known")
        sql_by_role=Counter(state for b in branches for s,state in b.entries if s.key==SQL)
        self.assertEqual(sql_by_role,{"known":3})
        states={s.key:state for b in branches for s,state in b.entries}
        self.assertEqual(states[PYTHON],"gap")
        self.assertEqual(states[ALT_SQL],"unknown")
        shown,next_for = display_keys(branches)
        self.assertTrue(all(skill.key in shown for skill,_ in next_for.values()))
        self.assertGreater(len({skill.key for skill,_ in next_for.values()}),1)

    def test_form_changes_all_branches_but_never_switches_goal_by_itself(self):
        token=self.store.save(None,"a",[EXCEL])
        status,headers,_=self.request(data={"skill":SQL,"level":"known"},token=token)
        self.assertEqual(status,"303 See Other")
        self.assertIsNone(self.store.route_choice(token,PIN))
        self.assertEqual(self.store.route_choice(token,LEVEL+SQL),"known")
        status,_,html=self.request(query=headers["Location"].partition("?")[2].partition("#")[0],token=token)
        self.assertEqual(status,"200 OK")
        self.assertIn("Дерево возможностей",html)
        self.assertIn('data-to="role-2"',html)
        self.assertIn('class="board-card known is-current is-focused"',html)
        self.assertIn("Уже умею · 3",html)
        self.assertEqual(html.count('data-node="profile"'),1)
        self.assertEqual(self.request(data={"skill":"forged","level":"known"},token=token)[0],"400 Bad Request")
        self.assertEqual(self.request(data={"pin":"z"},token=token)[0],"400 Bad Request")
        status,headers,_=self.request(data={"pin":"b"},token=token)
        self.assertEqual((status,headers["Location"]),("303 See Other","/opportunities?role=b"))
        self.assertEqual(self.request(query="",token=token)[1]["Location"],"/opportunities?role=b")

    def test_scenarios_reorder_alternatives_and_keep_explicit_goal(self):
        current=role("x","Current",[SQL,PYTHON,EXCEL,LISTEN])
        match=role("match","Related",[SQL,PYTHON,EXCEL,LISTEN,"other"])
        ready=role("ready","Ready",[EXCEL,LISTEN])
        practical=role("practical","Learn",[SQL,PYTHON])
        profiles={r.key:r for r in (current,match,ready,practical)}
        known={EXCEL,LISTEN}
        assessed={SQL,PYTHON,EXCEL,LISTEN}
        modes={name:build(current,profiles,assessed,known,scenario=name)
               for name in ("balance","ready","practice")}
        self.assertTrue(all(b[0].profession.key=="x" for b in modes.values()))
        self.assertEqual([modes[key][1].profession.key for key in modes],["match","ready","practical"])
        token=self.store.save(None,"a",[EXCEL])
        response=self.request(query="role=a&scenario=ready",data={"skill":SQL,"level":"known"},token=token)
        self.assertEqual(response[0],"303 See Other")
        self.assertIn("scenario=ready",response[1]["Location"])
        self.assertIsNone(self.store.route_choice(token,PIN))
        _,_,page=self.request(query="role=a&scenario=practice",token=token)
        self.assertIn('op-mode-practice" href=',page)
        self.assertIn('class="op-map scenario-practice"',page)
        self.assertIn('class="op-meter" aria-hidden="true"',page)
        self.assertIn("не прогноз трудоустройства",page)
        self.assertEqual(self.request(query="role=a&scenario=unsupported",token=token)[0],"400 Bad Request")

    def test_medal_once_even_with_alias_and_edited_result_no_automatic_proficiency(self):
        token=self.store.save(None,"a",[EXCEL])
        for key, evidence in [(SQL,"Отобрал и сверил четыре записи"),(ALT_SQL,"Проверил десять тестовых записей")]:
            result=self.request(data={"skill":key,"evidence":evidence},token=token)
            self.assertEqual(result[0],"303 See Other")
        attempts=self.store.attempts(token)
        self.assertEqual(len(attempts),1)
        self.assertEqual(attempts[0].case,BADGE+"filter-with-sql")
        self.assertIsNone(self.store.route_choice(token,LEVEL+SQL))
        self.assertIn('Достижения <span>1</span>',self.request(token=token)[2])
        self.assertIn('Достижения <span>0</span>',self.request()[2])
        self.assertEqual(self.request(data={"skill":PYTHON,"evidence":"мало"},token=token)[0],"400 Bad Request")
        self.assertEqual(self.request(query="role=unknown",token=token)[0],"404 Not Found")


if __name__ == "__main__":
    unittest.main()
