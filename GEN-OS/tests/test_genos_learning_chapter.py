import io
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
