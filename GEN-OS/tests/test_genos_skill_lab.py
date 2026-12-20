import unittest
from http.cookies import SimpleCookie

import test_genos_learning_chapter as chapter_test
from genos_workspace import accounts, skill_lab as lab
from genos_workspace.__main__ import create_app

NEURO = lab.url("neuro-trace")
AUTO = lab.url("auto-wiring")


class SkillLabTest(unittest.TestCase):
    setUp = chapter_test.LearningChapterTest.setUp
    request = chapter_test.LearningChapterTest.request

    def test_isolated_progress_and_idempotent_resume(self):
        self.assertIn("Распознать фазу", self.request(NEURO)[2])
        self.assertEqual(self.request(NEURO, {"step": "1", "answer": "2"})[0], "409 Conflict")
        self.assertEqual(self.request(NEURO, {"step": "0", "answer": "0"})[0], "422 Unprocessable Entity")
        self.assertEqual(self.cookie, "")
        self.assertEqual(self.request(NEURO, {"step": "0", "answer": "1"})[0], "303 See Other")
        self.assertIn("Сравнить два графика", self.request(NEURO)[2])
        self.assertIn("Распознать фазу", self.request(NEURO, use_cookie=False)[2])
        self.assertEqual(self.request(NEURO, {"step": "0", "answer": "1"})[0], "303 See Other")
        self.assertEqual(self.request(NEURO, {"step": "1", "answer": "2"})[0], "303 See Other")
        self.assertIn("Практика пройдена", self.request(NEURO)[2])
        self.assertIn("Проследить цепь", self.request(AUTO)[2])
        self.assertEqual(self.request(AUTO, {"step": "0", "answer": "0"})[0], "303 See Other")
        self.assertEqual(self.request(AUTO, {"step": "1", "answer": "1"})[0], "303 See Other")
        self.assertIn("Практика пройдена", self.request(AUTO)[2])
        token = SimpleCookie(self.cookie)["genos_local_profile"].value
        self.assertEqual(len(self.store.attempts(token)), 4)

    def test_closed_account_card_and_localization(self):
        auth = accounts.Accounts(self.store, "http://localhost")
        key = auth.issue("learner")
        self.app = create_app({}, self.store, account_origin=auth.origin, closed=True)
        self.assertEqual(self.request(NEURO)[0], "303 See Other")
        self.assertEqual(self.request(AUTO, {"step": "0", "answer": "0"})[0], "401 Unauthorized")
        _, headers, _ = self.request("/account", {"login": "learner", "key": key})
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertIn("Попробуй навык на деле", self.request("/account")[2])
        self.assertEqual(self.request(AUTO, {"step": "0", "answer": "0"})[0], "303 See Other")
        _, _, panel = self.request("/account")
        self.assertIn("Найти обрыв", panel)
        self.assertIn("Три линии развития", panel)
        page = self.request(AUTO + "&lang=uk")[2]
        self.assertIn("Знайти обрив", page)
        self.assertIn("skill=auto-wiring&amp;lang=en", page)
        self.assertIn("Find the open circuit", self.request(AUTO + "&lang=en")[2])

    def test_invalid_inputs_do_not_award_credit(self):
        self.assertEqual(self.request(AUTO, {"step": "0", "answer": "0"}, origin="https://elsewhere.example")[0],
                         "403 Forbidden")
        for form in ({"step": "1", "answer": ["0", "1"]}, {"step": "0", "answer": "3"},
                     {"step": "0", "answer": "0", "profile": "someone-else"}):
            self.assertEqual(self.request(AUTO, form)[0], "400 Bad Request")
        self.assertIn("Пройдено проверок · 0/2", self.request(AUTO)[2])
        self.assertEqual(self.request(lab.url("not-a-skill"))[0], "404 Not Found")
