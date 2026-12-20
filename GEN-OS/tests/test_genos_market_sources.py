import unittest
from wsgiref.util import setup_testing_defaults

from genos_workspace.__main__ import create_app
from genos_workspace.market_sources import LINKEDIN_EUROPE, LINKEDIN_TRENDS, ROBOTA_STAT, WORK_STAT


class EmptyMarket:
    def overview(self, *_):
        return {"markets": ["UA", "US"], "roles": [], "decisions": {}}

    def detail(self, *_):
        return dict(name_en="Test role", about_en="", vacancies=0, reviewed=0, suggested=0,
                    salary=[], observed_skills=[], related=[], reference_skills=[], examples=[])


class MarketSourcesTests(unittest.TestCase):
    def get(self, query):
        environ = {}
        setup_testing_defaults(environ)
        environ.update(PATH_INFO="/market", QUERY_STRING=query)
        status = []
        body = b"".join(create_app({}, market=EmptyMarket())(
            environ, lambda code, _headers: status.append(code))).decode()
        self.assertEqual(status[0], "200 OK")
        return body

    def test_two_verified_kyiv_links_and_distinct_regions(self):
        for code, target in [("13-2011.00", "accountant"), ("27-1024.00", "graphic-designer")]:
            with self.subTest(code=code):
                body = self.get(f"role=onet%3A{code}&market=UA&lang=en")
                self.assertIn("www.work.ua/salary-kyiv-", body)
                self.assertIn(f"prozora.robota.ua/salary/kyiv/{target}/all-rubrics", body)
                self.assertIn("three months", body)
                self.assertIn("30 days", body)
                self.assertIn(LINKEDIN_TRENDS, body)
                self.assertIn(LINKEDIN_EUROPE, body)
                self.assertIn("These are not Ukrainian employer requirements", body)
                self.assertIn("2026 · Europe", body)
                self.assertNotIn("40,000", body)

    def test_unmapped_ua_role_and_market_overview_link_to_selectors(self):
        for query in ("market=UA&lang=uk", "market=UA&role=onet%3A99-9999.00&lang=uk"):
            body = self.get(query)
            self.assertIn("Зарплатні орієнтири", body)
            self.assertIn(WORK_STAT, body)
            self.assertIn(ROBOTA_STAT, body)
            self.assertIn("Тренди навичок", body)
            self.assertNotIn("salary/kyiv/accountant", body)

    def test_ukrainian_salary_links_are_not_used_for_us_market(self):
        body = self.get("role=onet%3A13-2011.00&market=US&lang=ru")
        self.assertNotIn("www.work.ua", body)
        self.assertNotIn("prozora.robota.ua", body)
        self.assertIn("Тренды навыков", body)
        self.assertIn(LINKEDIN_TRENDS, body)
