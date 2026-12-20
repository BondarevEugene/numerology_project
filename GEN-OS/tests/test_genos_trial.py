import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlencode, urlsplit
from wsgiref.util import setup_testing_defaults

from genos_workspace import accounts, trial
from genos_workspace.__main__ import create_app
from genos_workspace.catalog import Profession, Skill
from genos_workspace.progress import ProgressStore

ORIGIN = "http://127.0.0.1:8090"
DESIGN = Profession(trial.ROLE, "Graphic Designers", "Design visuals.", (
    Skill("onet:skill:2.A.1.b", "Active Listening", "skill"),
    Skill("onet:tool:figma", "Figma", "tool"),
))
ANSWERS = {"fact": "Анонс выходит в пятницу, формат не согласован.",
           "question": "Где выйдет баннер и что должен сделать читатель?",
           "reply": "После согласования формата пришлю один эскиз.",
           "check": ["fact", "question", "reply"]}


class TrialTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.store = ProgressStore(Path(folder) / "progress.sqlite3")
        self.app = create_app({DESIGN.key: DESIGN}, self.store, account_origin=ORIGIN, closed=True)
        self.auth = accounts.Accounts(self.store, ORIGIN)
        self.key = self.auth.issue("learner")

    def request(self, address, form=None, cookie="", origin=ORIGIN):
        url = urlsplit(address)
        env = {}
        setup_testing_defaults(env)
        payload = urlencode(form or {}, doseq=True).encode()
        env.update(PATH_INFO=url.path, QUERY_STRING=url.query, HTTP_COOKIE=cookie,
                   HTTP_ORIGIN=origin, REQUEST_METHOD="GET" if form is None else "POST",
                   CONTENT_TYPE="application/x-www-form-urlencoded", CONTENT_LENGTH=str(len(payload)))
        env["wsgi.input"] = io.BytesIO(payload)
        response = []
        body = b"".join(self.app(env, lambda *result: response.append(result))).decode()
        return (*response[0], body)

    def login(self, address="/account", *, name="learner", key=None):
        status, headers, _ = self.request(address, {"login": name, "key": key or self.key})
        self.assertEqual(status, "303 See Other")
        cookie = next(v.split(";")[0] for k, v in headers if k == "Set-Cookie" and v.startswith("genos_session="))
        return cookie, dict(headers)["Location"]

    def test_task_before_role_and_saved_attempt_opens_graph(self):
        status, headers, _ = self.request(trial.link() + "&lang=uk")
        self.assertEqual(status, "303 See Other")
        login_path = dict(headers)["Location"]
        self.assertEqual(login_path, "/account?lang=uk&resume=banner")
        form = self.request(login_path)[2]
        self.assertIn("/account?resume=banner&amp;lang=uk", form)
        self.assertIn("resume=banner", self.request(login_path, {"login":"learner","key":"wrong"})[2])
        cookie, target = self.login(login_path)
        self.assertEqual(target, trial.link() + "&lang=uk")
        draft = self.request(target, cookie=cookie)[2]
        self.assertIn("Спробуй робоче завдання", draft)
        self.assertNotIn("За цим завданням — графічний дизайн", draft)
        self.assertIn("trial=banner", draft)
        status, headers, _ = self.request(trial.link(), ANSWERS, cookie)
        self.assertEqual(status, "303 See Other")
        self.assertEqual(dict(headers)["Location"], trial.link() + "#practice-result")
        for session in (cookie, self.login()[0]):
            result = self.request(target, cookie=session)[2]
            self.assertIn("За цим завданням — графічний дизайн", result)
            self.assertIn(ANSWERS["question"], result)
            self.assertIn("O*NET", result)
            self.assertIn("/opportunities?role=27-1024.00", result)
            self.assertIn("не оцінка рівня навички", result.lower())
        self.assertEqual(self.request("/opportunities?role=27-1024.00", cookie=cookie)[0], "200 OK")
        stranger = self.login(name="other", key=self.auth.issue("other"))[0]
        self.assertNotIn(ANSWERS["question"], self.request(target, cookie=stranger)[2])

    def test_home_keeps_direct_entry_and_only_known_trial_resumes(self):
        cookie, _ = self.login()
        home = self.request("/?lang=en", cookie=cookie)[2]
        self.assertLess(home.index('id="trial-title"'), home.index('id="role"'))
        self.assertIn("I already know my target role", home)
        self.assertIn('id="trial-title"', self.request("/account", cookie=cookie)[2])
        self.assertNotIn('id="trial-title"', self.request("/?role=" + trial.ROLE, cookie=cookie)[2])
        for address in ("/practice?case=support&trial=banner", "/practice?case=design&trial=banner&trial=other",
                        "/practice?case=design&trial=https://example.test"):
            self.assertNotIn("resume=", dict(self.request(address)[1])["Location"])
        for path in ("/account?resume=https://example.test", "/account?resume=banner&resume=other",
                     "/account?next=//example.test"):
            self.assertEqual(self.login(path)[1], "/account")
        self.assertEqual(self.request(trial.link(), ANSWERS, cookie, origin="https://example.test")[0], "403 Forbidden")

    def test_validation_keeps_trial_context_and_normal_practice_unchanged(self):
        cookie, _ = self.login()
        status, _, invalid = self.request(trial.link(), dict(ANSWERS, check=["fact"]), cookie)
        self.assertEqual(status, "422 Unprocessable Entity")
        self.assertIn("trial=banner", invalid)
        self.assertNotIn("За этой задачей — графический дизайн", invalid)
        standard = self.request("/practice?case=design", cookie=cookie)[2]
        self.assertIn("Контексты упражнения", standard)
        self.assertNotIn("ПРОБА ПРОФЕССИИ", standard)
