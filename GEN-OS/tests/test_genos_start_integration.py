"""Tests through the same authenticated WSGI handlers the browser uses."""

from datetime import UTC, datetime
import re
import unittest

import test_genos_learning_chapter as chapter_test
from genos_workspace import accounts
from genos_workspace.__main__ import create_app
from genos_workspace.start_baseline import PATH as BASELINE
from genos_workspace.start_week import PATH as WEEK


class StartingPointIntegrationTest(unittest.TestCase):
    setUp = chapter_test.LearningChapterTest.setUp
    request = chapter_test.LearningChapterTest.request

    def closed(self, *, selector=None):
        auth = accounts.Accounts(self.store, "http://localhost")
        self.keys = {login: auth.issue(login) for login in ("first", "second")}
        self.app = create_app({}, self.store, account_origin=auth.origin, closed=True, week_selector=selector)

    def login(self, login):
        self.cookie = ""
        status, headers, _ = self.request("/account", {"login": login, "key": self.keys[login]})
        self.assertEqual(status, "303 See Other")
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]

    def form_token(self, path):
        status, headers, body = self.request(path)
        self.assertEqual(status, "200 OK")
        self.assertEqual(headers["Cache-Control"], "no-store")
        return re.search(r'name="csrf" value="([0-9a-f]{64})"', body).group(1)

    def test_entry_keeps_the_closed_form_localized_and_separate(self):
        self.closed()
        for locale, label in (("ru", "Ключ доступа"), ("uk", "Ключ доступу"), ("en", "Access key")):
            with self.subTest(locale=locale):
                status, headers, body = self.request("/account?lang=" + locale)
                self.assertEqual((status, headers["Content-Language"]), ("200 OK", locale))
                self.assertIn('<div class="pilot-entry">', body)
                self.assertIn(label, body)
                self.assertIn('autocomplete="current-password"', body)
                self.assertIn('method="post" action="/account"', body)
                self.assertNotIn('class="account-nav"', body)
                self.assertNotIn('name="move"', body)
        status, _, body = self.request("/account?lang=ru", {"login": "first", "key": "wrong"})
        self.assertEqual(status, "401 Unauthorized")
        self.assertIn('<div class="pilot-entry">', body)
        self.assertIn('role="alert"', body)
        self.assertNotIn('value="wrong"', body)
        self.login("first")
        dashboard = self.request("/account")[2]
        self.assertIn('class="cab-shell"', dashboard)
        self.assertNotIn('<div class="pilot-entry">', dashboard)

    def test_baseline_is_private_optional_and_csrf_protected(self):
        self.closed()
        for path in ("/start", BASELINE, WEEK):
            self.assertEqual(self.request(path)[0], "303 See Other")
        self.login("first")
        self.assertIn("С чего начать развитие?", self.request("/account")[2])
        encrypted_word = "test label"
        result = {"action": "save", "group": "iq", "measured_on": "2025-01-12",
                  "iq_score": "105", "test_language": "en", "test_name": encrypted_word}
        self.assertEqual(self.request(BASELINE, result)[0], "403 Forbidden")
        result["csrf"] = self.form_token(BASELINE)
        self.assertEqual(self.request(BASELINE, result, origin="https://other.example")[0], "403 Forbidden")
        status, headers, _ = self.request(BASELINE + "?lang=uk", result)
        self.assertEqual((status, headers["Location"]), ("303 See Other", BASELINE + "?lang=uk"))
        self.assertIn(encrypted_word, self.request(BASELINE)[2])
        self.login("second")
        self.assertNotIn(encrypted_word, self.request(BASELINE)[2])
        self.assertEqual(self.request(BASELINE, result)[0], "403 Forbidden")

    def test_metrics_and_genesis_labels_reach_existing_routes(self):
        self.closed()
        self.login("first")
        for locale, launch, metrics in (
            ("ru", "Запустить Генезис", "Мои метрики"),
            ("uk", "Запустити Генезис", "Мої метрики"),
            ("en", "Launch Genesis", "My metrics"),
        ):
            with self.subTest(locale=locale):
                for path, label in (("/start", launch), (BASELINE, metrics)):
                    status, _, view = self.request(path + "?lang=" + locale)
                    self.assertEqual("200 OK", status)
                    self.assertRegex(view, rf'href="{path}" aria-current="page">.*?<span>{label}</span>')
                self.assertIn(f'<h1>{metrics}</h1>', view)

    def test_week_does_not_call_ai_without_checkbox_or_send_measurements(self):
        captured = []
        def selector(context):
            captured.append(context)
            return None
        self.closed(selector=selector)
        self.login("first")
        personal = {"csrf": self.form_token(BASELINE), "action": "save", "group": "iq",
                    "measured_on": "2025-01-12", "iq_score": "105", "test_language": "en",
                    "test_name": "personal-measurement-marker"}
        self.assertEqual(self.request(BASELINE, personal)[0], "303 See Other")
        def build(consent=False):
            form = {"action": "start", "priority": "mind", "minutes": "5", "zone": "UTC",
                    "vectors": ["mind", "body", "soul"], "csrf": self.form_token(WEEK)}
            if consent:
                form["ai"] = "yes"
            return self.request(WEEK, form)[0]
        self.assertEqual(build(), "303 See Other")
        self.assertEqual(captured, [])
        self.login("second")
        self.assertEqual(build(consent=True), "303 See Other")
        self.assertEqual(len(captured), 1)
        self.assertEqual(set(captured[0]), {"language", "priority", "minutes", "catalog"})
        self.assertNotIn("personal-measurement-marker", str(captured))
        self.assertNotIn("second", str(captured))
        page = self.request(WEEK, {"action": "complete", "date": datetime.now(UTC).date().isoformat(),
                                  "csrf": self.form_token(WEEK), "vector": "mind"})
        self.assertEqual(page[0], "303 See Other")
