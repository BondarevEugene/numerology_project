"""Progress navigation and persistence through the shipped closed-pilot HTTP routes."""

import re
import unittest

import test_genos_learning_chapter as chapter_test
from genos_workspace import accounts
from genos_workspace.__main__ import create_app


class PersonalProgressIntegrationTest(unittest.TestCase):
    setUp = chapter_test.LearningChapterTest.setUp
    request = chapter_test.LearningChapterTest.request

    def closed(self):
        auth = accounts.Accounts(self.store, "http://localhost")
        self.keys = {login: auth.issue(login) for login in ("first", "second")}
        self.app = create_app({}, self.store, account_origin=auth.origin, closed=True)

    def login(self, login):
        self.cookie = ""
        status, headers, _ = self.request("/account", {"login": login, "key": self.keys[login]})
        self.assertEqual(status, "303 See Other")
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]

    def test_navigation_and_private_progress(self):
        self.closed()
        for path in ("/progress", "/progress/courses"):
            self.assertEqual(self.request(path + "?lang=uk")[1]["Location"], "/account?lang=uk")
        self.login("first")
        overview = self.request("/account")[2]
        self.assertIn('href="/account#account-settings"', overview)
        self.assertIn('id="account-settings"', overview)
        self.assertIn('id="cab-section-links"', overview)
        self.assertIn('class="progress-overview progress-overview--compact"', overview)
        self.assertIn('href="/progress/courses"', overview)
        status, headers, body = self.request("/progress?lang=uk")
        self.assertEqual(status, "200 OK")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("Мій прогрес", body)
        self.assertIn('href="/progress?lang=en"', body)
        self.assertIn('aria-label="Розділи розвитку"', body)
        self.assertEqual(self.request("/progress", {"action": "save"})[0], "405 Method Not Allowed")

    def test_course_counts_update_without_leaking_names_or_other_accounts(self):
        self.closed()
        self.login("first")
        status, headers, course = self.request("/progress/courses")
        self.assertEqual((status, headers["Cache-Control"]), ("200 OK", "no-store"))
        csrf = re.search(r'name="csrf" value="([0-9a-f]{64})"', course).group(1)
        form = {"action": "add", "csrf": csrf, "name": "<Personal course>", "status": "in_progress",
                "total": "8", "finished": "3"}
        self.assertEqual(self.request("/progress/courses", form, origin="https://other.example")[0], "403 Forbidden")
        self.assertEqual(self.request("/progress/courses", form)[0], "303 See Other")
        page = self.request("/progress/courses")[2]
        self.assertIn("&lt;Personal course&gt;", page)
        self.assertNotIn("<Personal course>", page)
        self.assertIn("3/8", page)
        progress = self.request("/progress?lang=ru")[2]
        self.assertIn("Отмечено в процессе</dt><dd>1", progress)
        self.assertNotIn("Personal course", progress)
        self.login("second")
        self.assertNotIn("Personal course", self.request("/progress/courses")[2])
        self.assertNotIn("Отмечено в процессе</dt><dd>1", self.request("/progress?lang=ru")[2])
