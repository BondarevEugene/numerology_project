from contextlib import closing
from datetime import date
from io import BytesIO
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from wsgiref.util import setup_testing_defaults

from genos_workspace import jooble
from genos_workspace.__main__ import create_app
from genos_workspace.market import MarketSnapshot, Taxonomy, batches, build
from genos_workspace.reference import APP_ID


def example(i, title="Software Developer", **overrides):
    return {"id": i, "title": title, "location": "Київ, Україна", "company": "Приклад",
            "link": f"https://ua.jooble.org/jdp/{i}?utm_source=fixture", "salary": "40 000–50 000 грн/міс брутто",
            "snippet": "Python. DO_NOT_STORE_TEXT", "type": "Повна зайнятість",
            "updated": "2026-02-18T12:00:00Z", **overrides}


class JoobleTest(unittest.TestCase):
    def test_pay_requires_explicit_period_and_refuses_one_sided_or_malformed(self):
        self.assertEqual(jooble.salary("17,600 UAH"), (True, None))
        self.assertEqual(jooble.salary("від 10 000 грн/міс"), (True, None))
        self.assertEqual(jooble.salary("до 50 000 грн на місяць"), (True, None))
        self.assertEqual(jooble.salary("Договірна"), (False, None))
        self.assertIsNone(jooble.salary("55 000–40 000 грн/міс")[1])
        self.assertIsNone(jooble.salary("40.500 UAH per month")[1])
        self.assertIsNone(jooble.salary("40 000 грн/міс + бонус")[1])
        self.assertEqual(jooble.salary("40 000 – 55 000 грн/міс. нетто"),
                         (True, {"min": 40000, "max": 55000, "currency": "UAH", "period": "month", "basis": "net"}))
        self.assertEqual(jooble.salary("16 EUR per hour")[1]["period"], "hour")

    def test_geo_and_trusted_links(self):
        for place in ("Warsaw", "Remote", "Київ, Варшава", "Warsaw, Ukraine", ""):
            self.assertIsNone(jooble.normalized(example(1, location=place)))
        row = jooble.normalized(example(-1))
        self.assertEqual(row["url"], "https://ua.jooble.org/jdp/-1")
        self.assertEqual(row["source_updated"], "2026-02-18")
        for path in ("/desc/-1/?rgn=1#fragment", "/jdp/-1?elckey=ref"):
            with self.subTest(path=path):
                row = jooble.normalized(example(-1, link="https://ua.jooble.org" + path))
                self.assertEqual(row["url"], "https://ua.jooble.org" + path.split("?")[0].rstrip("/"))
        for url in ("https://jooble.org/jdp/123", "http://ua.jooble.org/jdp/123",
                    "https://me@ua.jooble.org/jdp/123", "https://ua.jooble.org/search?q=1",
                    "https://ua.jooble.org.evil.test/desc/123", "https://ua.jooble.org:443/desc/1",
                    "https://ua.jooble.org/desc/%2F123", "https://ua.jooble.org/desc/123/redirect",
                    "https://ua.jooble.org/desc/1\n2", "https://ua.jooble.org/desc/123?x=\\"):
            with self.assertRaises(ValueError):
                jooble.normalized(example(1, link=url))

    def test_probe_checks_the_ukrainian_endpoint_and_sanitizes_failures(self):
        class Stub:
            def __init__(self, status=None, body=b'{"jobs":[]}'):
                self.status, self.body = status, body

            def open(self, request, *, timeout):
                assert request.full_url == "https://ua.jooble.org/api/fixture-123"
                assert request.get_method() == "POST" and timeout == 10
                assert json.loads(request.data)["location"] == "Київ"
                if self.status:
                    raise HTTPError(request.full_url, self.status, "secret body", {}, None)
                return BytesIO(self.body)

        self.assertEqual(jooble.probe("fixture-123", "дизайнер", "Київ", opener=Stub()),
                         {"status": "ok", "jobs_on_first_page": 0})
        for code, reason in ((403, "Ukrainian key"), (404, "regional endpoint"), (429, "quota")):
            with self.assertRaisesRegex(ValueError, reason) as error:
                jooble.probe("fixture-123", "дизайнер", "Київ", opener=Stub(code))
            self.assertNotIn("fixture-123", str(error.exception))
        with self.assertRaisesRegex(ValueError, "unexpected response"):
            jooble.probe("fixture-123", "дизайнер", "Київ", opener=Stub(body=b"<html>"))
        with self.assertRaisesRegex(ValueError, jooble.KEY_ENV):
            jooble.probe("", "дизайнер", "Київ", opener=Stub())

    def test_live_import_requires_opt_in_and_uses_a_bounded_pilot(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            row = {"source":"jooble-pilot", "format":"jooble-ua", "market":"UA", "observed":date.today().isoformat(),
                   "keywords":"дизайнер", "location":"Київ", "pages":2}
            path.write_text(json.dumps([row]))
            with self.assertRaisesRegex(ValueError, "terms"):
                list(batches(path))
            path.write_text(json.dumps([dict(row, allow_live_import=True)]))
            with patch("genos_workspace.jooble.approved_jobs", return_value=iter([example(1)])) as fetch:
                [item] = list(batches(path))
                self.assertEqual(next(iter(item[3])).key, "1")
                fetch.assert_called_once_with("дизайнер", "Київ", 2)
        with self.assertRaisesRegex(ValueError, "one to three"):
            list(jooble.approved_jobs("дизайнер", "Київ", 4))

    def test_offline_pilot_three_different_occupations_and_salary_coverage(self):
        today = date.today().isoformat()
        roles = (("15-1252.00", "Software Developer"), ("27-1024.00", "Graphic Designer"),
                 ("43-6013.00", "Medical Secretary"))
        with TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / "reference.sqlite3"
            market = root / "market.sqlite3"
            with closing(sqlite3.connect(catalog)) as db, db:
                db.executescript(f"""
                    PRAGMA application_id={APP_ID};
                    CREATE TABLE edition(source,version);
                    INSERT INTO edition VALUES ('onet','test');
                    CREATE TABLE onet_profession(id,title,description);
                    CREATE TABLE onet_skill(role,id,label,kind);
                    CREATE TABLE onet_record(dataset,role,payload);
                    CREATE TABLE esco_concept(uri,kind,id,label_en,label_uk,description_en,description_uk);
                    CREATE TABLE esco_relation(occupation_uri,skill_uri,importance);
                """)
                db.executemany("INSERT INTO onet_profession VALUES (?,?,?)", [(r,t,t) for r,t in roles])
            ads = [example(idx*20+i+1, name) for idx, (_, name) in enumerate(roles) for i in range(5)]
            ads += [example(80, salary="50,000 UAH"), example(81, salary="Договірна"),
                    example(82, location="Warsaw"), ads[0],
                    example(83, link="https://ua.jooble.org/desc/1?ref=alternate"),
                    example(84, link="https://ua.jooble.org/search?q=1"), example(85, title=""),
                    example(86, salary="50 000 грн", link="https://ua.jooble.org/desc/86")]
            (root / "ads.json").write_text(json.dumps({"jobs": ads}), encoding="utf-8")
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps([{"source":"jooble-ua-test","format":"jooble-ua",
                "market":"UA","file":"ads.json","observed":today}]), encoding="utf-8")
            self.assertEqual(build(market, Taxonomy(catalog), batches(manifest)), {"suggested":18,"duplicate":2,"unverified_location":1,
                "unsupported_jooble_link":1,"invalid_jooble_record":1})
            snapshot = MarketSnapshot(market)
            overview = snapshot.overview("UA", today, today)
            self.assertEqual(len(overview["roles"]), 3)
            for index, (code, _) in enumerate(roles):
                detail = snapshot.detail("onet:"+code, "UA", today, today)
                self.assertEqual(detail["pay_coverage"], {"disclosed":7 if index == 0 else 5, "comparable":5})
                pay = detail["salary"][0]
                self.assertEqual((pay["n"], pay["median_min"], pay["median_max"]), (5,40000,50000))
                self.assertEqual(detail["examples"][0]["employment"], "Повна зайнятість")
                self.assertNotIn("DO_NOT_STORE_TEXT", repr(detail))
            application = create_app({}, market=snapshot)
            environ = {}
            setup_testing_defaults(environ)
            environ.update(PATH_INFO="/market", QUERY_STRING="role=onet%3A15-1252.00&lang=uk")
            body = b"".join(application(environ, lambda *_: None)).decode()
            self.assertIn("Суму вказали:", body)
            self.assertIn("7 / 8", body)
            self.assertIn("https://ua.jooble.org/desc/86", body)
            self.assertNotIn("https://ua.jooble.org/search", body)
            self.assertIn("Повна зайнятість", body)
            self.assertIn("40,000", body)
            self.assertNotIn("DO_NOT_STORE_TEXT", body)
            # Existing version-one snapshots remain readable without fake coverage.
            with closing(sqlite3.connect(market)) as db, db:
                for col in ("salary_disclosed", "employment", "source_updated"):
                    db.execute(f"ALTER TABLE vacancy DROP COLUMN {col}")
                db.execute("PRAGMA user_version=1")
            self.assertIsNone(snapshot.detail("onet:15-1252.00", "UA", today, today)["pay_coverage"])


if __name__ == "__main__":
    unittest.main()
