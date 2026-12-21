"""Signed-in movement workflow, calendar edges and no-data assumptions."""
from datetime import date, timedelta
import re
import unittest
from unittest.mock import patch

import test_genos_start_integration as start_fixture
from genos_workspace import body_plan as body

DAY = date(2026, 12, 21)
SETUP = {
    "action": "start", "eligible": "yes", "goal": "endurance", "zone": "Europe/Kyiv",
    "days": "3", "routine": "new", "time": "15", "space": "both",
}


class BodyPlanIntegrationTest(unittest.TestCase):
    setUp = start_fixture.StartingPointIntegrationTest.setUp
    request = start_fixture.StartingPointIntegrationTest.request
    closed = start_fixture.StartingPointIntegrationTest.closed
    login = start_fixture.StartingPointIntegrationTest.login
    form_token = start_fixture.StartingPointIntegrationTest.form_token

    def open_week(self):
        view = self.request(body.PATH)[2]
        return re.search(r'name="week" value="([0-9]+)"', view)[1], view

    def test_full_branching_week_and_owner_isolation(self):
        self.closed()
        self.assertEqual(self.request(body.PATH)[0], "303 See Other")
        self.login("first")
        token = self.form_token(body.PATH)
        def submit(**values):
            return self.request(body.PATH, {"csrf": token, **values})[0]

        with patch.object(body, "_today", return_value=DAY) as clock:
            self.assertEqual(submit(**SETUP), "303 See Other")
            self.assertEqual(submit(**SETUP), "400 Bad Request")
            wk, view = self.open_week()
            self.assertIn("5 мин в расписании", view)
            self.assertEqual(view.count('class="body-rest"'), 4)
            self.assertIn(body.WHO, view)
            self.assertIn('href="/start/baseline"', view)
            self.assertEqual(submit(week=wk, action="swap", day="0", exercise="indoor"), "303 See Other")
            self.assertIn("Ходьба в помещении</h3>", self.open_week()[1])
            self.assertEqual(submit(week=wk, action="done", day="2", actual="3"), "400 Bad Request")
            self.assertEqual(submit(week=wk, action="done", day="0", actual="199"), "400 Bad Request")
            self.assertEqual(submit(week=wk, action="done", day="0", actual="4"), "303 See Other")
            self.assertEqual(submit(week=wk, action="swap", day="0", exercise="walk"), "400 Bad Request")
            self.assertIn('class="body-meter" value="1" max="3"', self.open_week()[1])
            self.assertEqual(submit(week=wk, action="review", decision="ease", eligible="yes"), "400 Bad Request")
            clock.return_value += timedelta(days=3)
            self.assertEqual(submit(week=wk, action="skip", day="2"), "303 See Other")
            self.assertIn("Пропущено", self.open_week()[1])
            self.assertEqual(submit(week=wk, action="clear", day="2"), "303 See Other")
            self.assertNotIn('data-state="skip"', self.open_week()[1])
            clock.return_value = DAY + timedelta(days=7)
            self.assertEqual(submit(week=wk, action="review", decision="ease"), "400 Bad Request")
            self.assertEqual(submit(week=wk, action="review", decision="ease", eligible="yes"), "303 See Other")
            next_week, review = self.open_week()
            self.assertNotEqual(wk, next_week)
            self.assertIn("3 мин в расписании", review)
            self.assertIn('class="body-meter" value="0" max="2"', review)
            self.assertIn("<strong>1/3</strong> · 4 мин", review)
            self.assertEqual(submit(week=wk, action="pause"), "400 Bad Request")
            self.login("second")
            private_token = self.form_token(body.PATH)
            self.assertNotIn("<strong>1/3</strong>", self.request(body.PATH)[2])
            self.assertEqual(self.request(body.PATH, {"csrf": private_token, "week": next_week,
                                                      "action": "pause"})[0], "400 Bad Request")
            self.login("first")
            self.assertEqual(self.request(body.PATH, {"csrf": self.form_token(body.PATH),
                                                      "week": next_week, "action": "pause"})[0], "303 See Other")
            self.assertIn("Собрать первую неделю", self.request(body.PATH)[2])

    def test_disallowed_setup_and_localized_entry(self):
        self.closed()
        self.login("first")
        token = self.form_token(body.PATH)
        for invalid in (
            {"eligible": ""}, {"zone": "Invalid/Zone"}, {"time": "60"},
            {"goal": "strength", "space": "outdoors", "equipment": "chair"},
            {"goal": "strength", "equipment": []}, {"goal": "rehab"},
        ):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.request(body.PATH, {**SETUP, **invalid, "csrf": token})[0], "400 Bad Request")
        self.assertEqual(self.request(body.PATH, SETUP)[0], "403 Forbidden")
        self.assertEqual(self.request(body.PATH, {**SETUP, "csrf": token}, origin="https://example.org")[0],
                         "403 Forbidden")
        for locale, title in (("ru", "Тело · движение"), ("uk", "Тіло · рух"), ("en", "Body · movement")):
            with self.subTest(locale=locale):
                self.assertIn(f"<h1>{title}</h1>", self.request(f"{body.PATH}?lang={locale}")[2])
        form = {**SETUP, "goal": "strength", "space": "indoors", "equipment": "chair", "csrf": token}
        self.assertEqual(self.request(body.PATH, form)[0], "303 See Other")
        wk, view = self.open_week()
        self.assertIn("Вставание со стула</h3>", view)
        self.assertNotIn('value="swap"', view)
        self.assertEqual(self.request(body.PATH, {"csrf": token, "week": wk, "action": "swap",
                                                  "exercise": "wall", "day": "0"})[0], "400 Bad Request")

    def test_choose_alternative_for_next_week_without_increasing_dose(self):
        self.closed()
        self.login("first")
        token = self.form_token(body.PATH)
        with patch.object(body, "_today", return_value=DAY) as clock:
            self.assertEqual(self.request(body.PATH, {**SETUP, "csrf": token})[0], "303 See Other")
            wk, _ = self.open_week()
            clock.return_value += timedelta(days=7)
            form = {"csrf": token, "week": wk, "action": "review", "decision": "change", "eligible": "yes"}
            self.assertEqual(self.request(body.PATH, form)[0], "303 See Other")
            markup = self.open_week()[1]
            self.assertEqual(markup.count("Ходьба в помещении</h3>"), 3)
            self.assertEqual(markup.count("5 мин в расписании"), 3)
