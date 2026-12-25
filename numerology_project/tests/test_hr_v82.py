import unittest
from datetime import date

from hr_v82 import app, make_report


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_home_and_css(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"v8.2 PRO", page.data)
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertNotIn("Set-Cookie", page.headers)
        css = self.client.get("/static/hr_v82.css")
        self.addCleanup(css.close)
        self.assertEqual(css.status_code, 200)
        self.assertEqual(self.client.get("/healthz").json["service"], "genesis-hr-v82")

    def test_historical_archetype_and_matrix(self):
        result = make_report(date(1988, 7, 17))
        self.assertEqual(result["number"], "5")  # Full historical v8.2 method, not the Telegram portrait.
        self.assertEqual(result["matrix"]["1"], "1111")
        self.assertEqual(result["matrix"]["6"], "")
        self.assertEqual(result["advanced"]["chart_data"]["values"][5], 0)
        one_digit_day = self.client.post("/", data={"birth": "2020-10-01"})
        self.assertEqual(one_digit_day.status_code, 200)
        self.assertIn("Психоматрица".encode(), one_digit_day.data)

    def test_symbolic_pair_is_not_a_constant_percentage(self):
        page = self.client.post("/", data={"birth": "2020-10-01", "partner": "2000-10-08"})
        self.assertIn("Аркан пары: 9".encode(), page.data)
        self.assertNotIn(b"85%", page.data)
        self.assertEqual(make_report(date(2020, 10, 1), date(2000, 10, 15))["pair"], 7)

    def test_wrong_dates_do_not_build_reports_or_pdfs(self):
        for data in ({"birth": "2001-02-29"}, {"birth": "2999-02-01"},
                     {"birth": "1800-02-01"}, {"birth": "2004-02-29", "partner": "bad"}):
            with self.subTest(data=data):
                page = self.client.post("/", data={**data, "action": "pdf"})
                self.assertEqual(page.status_code, 400)
                self.assertIn(b'role="alert"', page.data)

    def test_pdf_download(self):
        pdf = self.client.post("/", data={"birth": "2004-02-29", "action": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, "application/pdf")
        self.assertIn("attachment", pdf.headers["Content-Disposition"])
        self.assertTrue(pdf.data.startswith(b"%PDF-"))
        self.assertGreater(len(pdf.data), 1000)


if __name__ == "__main__":
    unittest.main()
