import io
from http.cookies import SimpleCookie
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode, urlsplit
from wsgiref.util import setup_testing_defaults

from genos_workspace import learning_chapter as lc
from genos_workspace.__main__ import create_app
from genos_workspace.progress import ProgressStore

URL = lc.url("facilitation")
RETRO = lc.url("facilitation", "retro")
BRIEF = lc.url("facilitation", "brief")


class LearningChapterTest(unittest.TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory()))
        self.store = ProgressStore(path / "progress.db")
        self.app = create_app({}, self.store)
        self.cookie = ""

    def request(self, address, form=None, *, origin="http://localhost", use_cookie=True, app=None):
        parts = urlsplit(address)
        body = urlencode(form or {}, doseq=True).encode()
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=parts.path, QUERY_STRING=parts.query,
                   HTTP_HOST="localhost", HTTP_COOKIE=self.cookie if use_cookie else "",
                   HTTP_ORIGIN=origin, REQUEST_METHOD="GET" if form is None else "POST",
                   CONTENT_TYPE="application/x-www-form-urlencoded", CONTENT_LENGTH=str(len(body)))
        env["wsgi.input"] = io.BytesIO(body)
        reply = []
        page = b"".join((app or self.app)(env, lambda status, headers: reply.append((status, headers)))).decode()
        status, headers = reply[0]
        for key, value in headers:
            if key == "Set-Cookie" and value.startswith("genos_local_profile="):
                self.cookie = value.split(";",1)[0]
        return status, dict(headers), page

    def complete_chapter(self):
        for step, form in enumerate((
            {"answer":"1"}, {"answer":"0"},
            {"answer":"Идея тихого участника","reflection":"Сначала даю всем минуту подумать"},
        )):
            self.assertEqual(self.request(URL, {"step":f"step-{step}", **form})[0],"303 See Other")

    def test_paths_resume_and_unlock_after_recorded_result_only(self):
        self.assertIn("Начать главу",self.request("/learning?topic=people")[2])
        self.assertIn("0/3",self.request(URL)[2])
        self.assertEqual(self.request(BRIEF)[0],"409 Conflict")
        self.assertEqual(self.request(URL,{"step":"step-1","answer":"0"})[0],"409 Conflict")
        self.assertEqual(self.request(URL,{"step":"step-0","answer":"0"})[0],"422 Unprocessable Entity")
        self.assertIn("0/3",self.request(URL)[2])
        self.assertEqual(self.request(URL,{"step":"step-0","answer":"1"})[0],"303 See Other")
        self.assertIn("Продолжить главу",self.request("/learning?topic=people")[2])
        self.assertIn("1/3",self.request(URL)[2])
        self.assertIn("0/3",self.request(URL,use_cookie=False)[2])
        self.complete_chapter()  # reposting step 0 does not count a second time
        self.assertIn("Открыты две ветки применения",self.request(URL)[2])
        for branch in (RETRO, BRIEF):
            self.assertEqual(self.request(branch)[0],"200 OK")
        form={"step":"branch-retro","answer":"Какие препятствия мы заметили до релиза?"}
        self.assertEqual(self.request(RETRO,form)[0],"303 See Other")
        self.assertEqual(self.request(RETRO,form)[0],"303 See Other")
        token=self.cookie.split("=",1)[1]
        self.assertEqual(len(self.store.attempts(token)),4)
        self.assertIn("Ответ сохранён",self.request(RETRO)[2])
        self.assertNotIn("Ответ сохранён",self.request(BRIEF)[2].split('<h2>Где применить дальше')[0])
        self.assertEqual(self.request(RETRO,use_cookie=False)[0],"409 Conflict")

    def test_invalid_payload_private_pilot_and_localization(self):
        self.assertEqual(self.request(URL,{"step":"step-0","answer":"1"},origin="https://elsewhere.example")[0],"403 Forbidden")
        self.assertEqual(self.request(URL,{"step":"step-0","answer":["1","0"]})[0],"400 Bad Request")
        self.assertEqual(self.request(URL,{"step":"step-0","answer":"8"})[0],"400 Bad Request")
        self.assertIn("Дати голос усій групі",self.request(URL+"&lang=uk")[2])
        self.assertIn("Give everyone a voice",self.request(URL+"&lang=en")[2])
        closed=create_app({},self.store,account_origin="http://localhost",closed=True)
        status, headers,_=self.request(URL,app=closed)
        self.assertEqual(status,"303 See Other")
        self.assertTrue(headers["Location"].startswith("/account?"))
        self.complete_chapter()
        self.assertIn("branch=retro&amp;lang=uk",self.request(RETRO+"&lang=en")[2])


    def test_follow_on_chapters_unlock_independently_and_can_be_completed(self):
        retro_chapter = lc.url("retro-experiment")
        brief_chapter = lc.url("brief-criteria")
        self.complete_chapter()
        for locked in (retro_chapter, brief_chapter):
            self.assertEqual(self.request(locked)[0], "409 Conflict")
            self.assertEqual(self.request(locked, {"step": "step-0", "answer": "0"})[0], "409 Conflict")
        self.request(BRIEF, {"step": "branch-brief", "answer": "Что именно люди должны увидеть на телефоне?"})
        self.assertIn("Перейти к главе: От ожиданий к критериям", self.request(BRIEF)[2])
        self.assertEqual(self.request(brief_chapter)[0], "200 OK")
        self.assertEqual(self.request(retro_chapter)[0], "409 Conflict")
        self.assertEqual(self.request(brief_chapter, {"step": "step-0", "answer": "1"})[0], "303 See Other")
        self.assertIn("1/2", self.request(brief_chapter)[2])
        self.assertEqual(self.request(brief_chapter,use_cookie=False)[0], "409 Conflict")
        self.assertEqual(self.request(brief_chapter, {
            "step": "step-1", "answer": "Мобильный экран и бумажный макет.",
            "reflection": "Проверим чтение заголовка на телефоне."})[0], "303 See Other")
        self.assertIn("Практика записана", self.request(brief_chapter)[2])
        self.request(RETRO, {"step": "branch-retro", "answer": "Что мы знаем о времени ожидания ревью?"})
        self.assertEqual(self.request(retro_chapter)[0], "200 OK")
        self.assertIn("Практика записана", self.request(brief_chapter)[2])

    def test_account_has_three_distinct_lines_and_counts_only_completed_chapters(self):
        from genos_workspace.accounts import Accounts

        auth = Accounts(self.store, "http://localhost")
        key = auth.issue("learner")
        closed = create_app({}, self.store, account_origin="http://localhost", closed=True)
        status, headers, _ = self.request("/account", {"login": "learner", "key": key}, app=closed)
        self.assertEqual(status, "303 See Other")
        jar = SimpleCookie()
        jar.load(headers["Set-Cookie"])
        self.cookie = f'genos_session={jar["genos_session"].value}'
        page = self.request("/account", app=closed)[2]
        for word in ("Разум", "Тело", "Душа"):
            self.assertIn(f"<h3>{word}</h3>", page)
        self.assertEqual(page.count("Материалы есть; отдельного маршрута пока нет."), 1)
        self.assertIn("Пройдено глав: 0/3", page)
        for i, values in enumerate(({"answer": "1"}, {"answer": "0"}, {
            "answer": "Один человек предложил иной вариант.",
            "reflection": "Дам минуту на индивидуальное обдумывание.",
        })):
            self.assertEqual(self.request(URL, {"step": f"step-{i}", **values}, app=closed)[0], "303 See Other")
        self.assertIn("Пройдено глав: 1/3", self.request("/account", app=closed)[2])
        self.assertIn("Войти в GEN-OS", self.request("/account", use_cookie=False, app=closed)[2])

    def test_overview_points_to_real_next_action_and_never_links_locked_chapters(self):
        state = {key: set() for key in lc.CHAPTERS}
        page = lc.dashboard(state)
        self.assertIn(f'class="lc-lane-next" href="{URL}"', page)
        self.assertNotIn('chapter=retro-experiment', page)
        self.assertNotIn('chapter=brief-criteria', page)
        state[lc.ROOT] = {"step-0", "step-1", "step-2", "branch-retro", "branch-brief"}
        state["brief-criteria"] = {"step-0"}
        page = lc.dashboard(state)
        self.assertIn('class="lc-lane-next" href="/learning/chapter?chapter=brief-criteria"', page)
        self.assertIn("Пройдено глав: 1/3", page)
        state["retro-experiment"] = {"step-0", "step-1"}
        state["brief-criteria"].add("step-1")
        page = lc.dashboard(state)
        self.assertIn("Маршрут пройден", page)
        self.assertIn("Пройдено глав: 3/3", page)
        self.assertEqual(page.count("Материалы есть; отдельного маршрута пока нет."), 1)

    def test_listening_is_independent_and_opens_two_practice_contexts(self):
        listen = lc.url(lc.VALUES_ROOT)
        disagree = lc.url(lc.VALUES_ROOT, "disagreement")
        support = lc.url(lc.VALUES_ROOT, "support")
        page = self.request(listen)[2]
        self.assertIn("Сначала услышать", page)
        self.assertNotIn("От догадки к эксперименту", page)
        self.assertIn("0/3", page)
        self.assertEqual(self.request(disagree)[0], "409 Conflict")
        self.assertEqual(self.request(listen, {"step":"step-0", "answer":"0"})[0], "422 Unprocessable Entity")
        self.assertEqual(self.request(listen, {"step":"step-0", "answer":"1"})[0], "303 See Other")
        self.assertEqual(self.request(listen, {"step":"step-1", "answer":"0"})[0], "303 See Other")
        self.assertEqual(self.request(listen, {"step":"step-2", "answer":"Не знаю", "reflection":"Не знаю"})[0],
                         "422 Unprocessable Entity")
        self.assertEqual(self.request(support)[0], "409 Conflict")
        self.assertEqual(self.request(listen, {"step":"step-2", "answer":"Тебе не хватало ясных ожиданий.",
                                             "reflection":"Я правильно понял, что прерывания были не главным?"})[0],
                         "303 See Other")
        self.assertIn("Открыты две ветки применения", self.request(listen)[2])
        self.assertEqual(self.request(support)[0], "200 OK")
        self.assertEqual(self.request(disagree, {"step":"branch-disagreement",
                                              "answer":"Что ты имел в виду, когда предложил встретиться вечером?"})[0],
                         "303 See Other")
        self.assertEqual(self.request(disagree,use_cookie=False)[0],"409 Conflict")
        self.assertEqual(self.request(RETRO)[0], "409 Conflict")
        self.assertIn("Спочатку почути", self.request(listen+"&lang=uk")[2])
        token=self.cookie.split("=",1)[1]
        dashboard=lc.dashboard(lc.progress(self.store,token))
        self.assertIn("Глава пройдена · 3/3",dashboard)
        self.assertIn("Пройдено глав: 0/3",dashboard)
