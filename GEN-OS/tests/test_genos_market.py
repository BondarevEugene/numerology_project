import csv
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from wsgiref.util import setup_testing_defaults

from genos_workspace.__main__ import create_app
from genos_workspace.market import MarketSnapshot, Taxonomy, batches, build, lever_listing, listing
from genos_workspace.reference import APP_ID

ESCO_ID = "11111111-1111-1111-1111-111111111111"
ESCO_URI = "http://data.europa.eu/esco/occupation/" + ESCO_ID
ROLE = "onet:15-1252.00"
SINCE, UNTIL = "2026-01-01", "2026-12-31"


class MarketTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.reference = self.root / "reference.sqlite3"
        self.market = self.root / "market.sqlite3"
        with closing(sqlite3.connect(self.reference)) as db, db:
            db.executescript(f"""
                PRAGMA application_id={APP_ID};
                CREATE TABLE edition(source,version);
                INSERT INTO edition VALUES ('esco','1.2.1'),('onet','30.3');
                CREATE TABLE onet_profession(id,title,description);
                INSERT INTO onet_profession VALUES
                    ('15-1252.00','Software Developer','Build software.'),
                    ('15-1232.00','Support Specialist','Support users.');
                CREATE TABLE onet_skill(role,id,label,kind);
                INSERT INTO onet_skill VALUES
                    ('15-1252.00','onet:tool:python','Python','tool'),
                    ('15-1252.00','onet:skill:critical','Critical Thinking','transferable'),
                    ('15-1252.00','onet:tool:go','Go','tool'),
                    ('15-1232.00','onet:skill:listen','Active Listening','transferable');
                CREATE TABLE onet_record(dataset,role,payload);
                INSERT INTO onet_record VALUES
                    ('Job Titles','15-1252.00','["15-1252.00","Developer","n/a","test"]'),
                    ('Job Titles','15-1232.00','["15-1232.00","Shared Name","n/a","test"]'),
                    ('Job Titles','15-1252.00','["15-1252.00","Shared Name","n/a","test"]');
                CREATE TABLE esco_concept(uri,kind,id,label_en,label_uk,description_en,description_uk);
                INSERT INTO esco_concept VALUES
                    ('{ESCO_URI}','occupation','{ESCO_ID}','Software Developer','Розробник/Розробниця',
                     'Write software.','Розробляє програмне забезпечення.'),
                    ('esco:skill:4','skill','s04','Software testing','Тестування програм','', '');
                CREATE TABLE esco_relation(occupation_uri,skill_uri,importance);
                INSERT INTO esco_relation VALUES ('{ESCO_URI}','esco:skill:4','essential');
            """)
        self.tax = Taxonomy(self.reference)

    def vacancy(self, i, **overrides):
        return listing({"id":str(i), "title":"Software Developer", "url":f"https://jobs.example.org/{i}",
                        "requirements":"Python and Critical Thinking. Go to the office. PRIVATE_SOURCE_TEXT",
                        "occupation":ROLE, "salary":{"min":20+i,"max":30+i,"currency":"USD","period":"hour",
                                                     "basis":"gross"}, **overrides})

    def import_jobs(self, items):
        return build(self.market, self.tax, [("test", "UA", "2026-12-19", items, "normalized")])

    def test_crosswalk_uses_real_csv_headers_and_does_not_flatten_broad_match(self):
        heading = ["O*NET Id","O*NET Title","O*NET Description","ESCO or ISCO URI",
                   "ESCO or ISCO Title","ESCO or ISCO Description","Type of Match"]
        path = self.root / "map.csv"
        for kind, result in (("broadMatch", ""), ("exactMatch", "esco:" + ESCO_ID)):
            self.tax = Taxonomy(self.reference)
            with path.open("w", encoding="utf-8-sig", newline="") as f:
                csv.writer(f).writerows([["Classification 1 Version", "O*NET-SOC 2019"], heading,
                    ["15-1252.00","","",ESCO_URI,"","",kind],
                    ["15-1252.00","","","http://data.europa.eu/esco/isco/C123","","","exactISCO"]])
            self.assertEqual(self.tax.crosswalk(path), {"accepted_rows":1, "unresolved_rows":1})
            self.assertEqual(self.tax.occupation(self.vacancy(0, occupation=""))[0], result)
            self.assertEqual(self.tax.profile(ROLE)["related"][0]["row_relation"], kind)
        uk = self.vacancy(9, occupation="", title="Розробниця")
        self.assertEqual(self.tax.occupation(uk)[0], "esco:" + ESCO_ID)

    def test_separates_salary_evidence_lifecycle_and_review_status(self):
        ads = [self.vacancy(i) for i in range(5)]
        mixed = self.vacancy(9, salary={"min":100,"max":200,"currency":"EUR","period":"month","basis":"net"})
        dup = self.vacancy(16,url=ads[0].url+"?utm_source=dup")
        ambiguous = self.vacancy(21,occupation="",title="Shared Name")
        none = self.vacancy(22,occupation="",title="Unknown private job")
        missing = self.vacancy(23,salary=None)
        self.assertEqual(self.import_jobs([*ads,mixed,dup,ambiguous,none,missing]),
                         {"reviewed":7,"duplicate":1,"ambiguous":1,"unmapped":1})
        snapshot = MarketSnapshot(self.market)
        detail = snapshot.detail(ROLE,"UA",SINCE,UNTIL)
        self.assertEqual(detail["vacancies"],7)
        pay = {row["currency"]: row for row in detail["salary"]}
        self.assertEqual((pay["USD"]["n"],pay["USD"]["median_min"],pay["USD"]["median_max"]),(5,22,32))
        self.assertIsNone(pay["EUR"]["median_min"])
        self.assertEqual({row["name_en"] for row in detail["observed_skills"]},{"Python","Critical Thinking"})
        self.assertNotIn("PRIVATE_SOURCE_TEXT",str(snapshot.review())+str(detail))
        self.assertEqual(len(snapshot.review()[0]["proposals"]),2)
        self.assertEqual(snapshot.detail(ROLE,"CA",SINCE,UNTIL)["salary"],[])
        self.assertEqual(snapshot.detail(ROLE,"UA",SINCE,"2026-11-30")["vacancies"],0)

    def test_comparison_is_an_occupation_gap_not_a_personal_grade(self):
        self.import_jobs([self.vacancy(1)])
        result = MarketSnapshot(self.market).compare("onet:15-1232.00", ROLE, "UA", SINCE, UNTIL)
        self.assertEqual(result["shared_reference_skills"], [])
        self.assertEqual(result["target_only_reference_skills"][0]["mentions"],1)
        self.assertNotIn("proficiency", result["target_only_reference_skills"][0])
        self.assertEqual(result["target_vacancies_in_sample"],1)

    def test_replacement_is_atomic_and_reference_is_never_replaced(self):
        self.import_jobs([self.vacancy(1)])
        def bad_input():
            yield self.vacancy(2)
            yield self.vacancy(3,occupation="onet:absent")
        with self.assertRaises(ValueError):
            self.import_jobs(bad_input())
        self.assertEqual(MarketSnapshot(self.market).detail(ROLE,"UA",SINCE,UNTIL)["vacancies"],1)
        with self.assertRaises(ValueError):
            build(self.reference,self.tax,[])

    def test_lever_preserves_declared_pay_but_never_guesses_market(self):
        row = {"id":"demo","text":"Developer","hostedUrl":"https://jobs.lever.co/example/abc",
               "categories":{"location":"Remote (multiple sites)"},"descriptionPlain":"Python",
               "salaryRange":{"min":50,"max":60,"currency":"USD","interval":"per-hour-wage"}}
        item = lever_listing(row,"Example")
        self.assertEqual(item.pay.period,"hour")
        self.assertEqual(lever_listing({**row,"salaryRange":{"currency":"USD","interval":"unknown"}},"").pay,None)
        raw = self.root / "lever.json"
        raw.write_text(json.dumps([row]))
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps([{"source":"lever-sample","market":"ZZ","format":"lever",
                                         "file":"lever.json","observed":date.today().isoformat()}]))
        build(self.market,self.tax,batches(manifest))
        detail = MarketSnapshot(self.market).detail(ROLE,"ZZ","2000-01-01",date.today().isoformat())
        self.assertEqual(detail["vacancies"],1)
        self.assertFalse(detail["salary"])
        with self.assertRaises(ValueError):
            listing({"id":"bad","url":"javascript:alert(1)","title":"Bad"})

    def test_catalogue_screen_is_disabled_by_default_and_preserves_filters(self):
        self.import_jobs([self.vacancy(1)])
        def request(app, path, query=""):
            env = {}
            setup_testing_defaults(env)
            env.update(PATH_INFO=path,QUERY_STRING=query)
            returned = []
            body = b"".join(app(env,lambda status, headers: returned.append(status))).decode()
            return returned[0],body
        self.assertEqual(request(create_app({}),"/market")[0],"404 Not Found")
        app = create_app({},market=MarketSnapshot(self.market))
        status, text = request(app,"/market",f"market=UA&since={SINCE}&until={UNTIL}&role=onet%3A15-1252.00&lang=uk")
        self.assertEqual(status,"200 OK")
        self.assertIn("Каталог ринку праці",text)
        self.assertIn("https://jobs.example.org/1",text)
        self.assertIn("Недостатньо даних",text)
        self.assertIn("role=onet%3A15-1252.00",text)
        self.assertIn("До списку професій",text)
        self.assertNotIn("PRIVATE_SOURCE_TEXT",text)
        self.assertEqual(request(app,"/market","market=Ukraine")[0],"400 Bad Request")
