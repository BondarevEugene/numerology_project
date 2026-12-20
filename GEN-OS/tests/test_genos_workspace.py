import io
from pathlib import Path
import unittest
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

from genos_workspace.__main__ import create_app
from genos_workspace.catalog import ARCHIVE, load_catalog

SUPPORT = "15-1232.00"
PROGRAMMERS = "15-1251.00"


class WorkspaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog(ARCHIVE)
        cls.app = staticmethod(create_app(cls.catalog))

    def request(self, *, query="", method="GET", body="", path="/"):
        env = {}
        setup_testing_defaults(env)
        raw = body.encode()
        env.update(PATH_INFO=path, QUERY_STRING=query, REQUEST_METHOD=method,
                   CONTENT_LENGTH=str(len(raw)))
        env["wsgi.input"] = io.BytesIO(raw)
        reply = []
        output = self.app(env, lambda status, headers: reply.append(status))
        return reply[0], b"".join(output).decode()

    def test_real_occupations_and_links(self):
        support = self.catalog[SUPPORT]
        programmer = self.catalog[PROGRAMMERS]
        self.assertEqual(support.title, "Computer User Support Specialists")
        self.assertIn("Active Listening", {s.name for s in support.skills})
        self.assertIn("Programming", {s.name for s in programmer.skills})
        self.assertTrue(any(s.kind == "tool" for s in programmer.skills))

    def test_same_archive_has_same_snapshot_without_duplicate_links(self):
        self.assertEqual(self.catalog, load_catalog(ARCHIVE))
        for occupation in self.catalog.values():
            keys = [s.key for s in occupation.skills]
            self.assertEqual(len(keys), len(set(keys)))

    def test_user_can_open_a_role_and_mark_a_skill(self):
        status, home = self.request()
        self.assertEqual(status, "200 OK")
        self.assertIn("Открыть навыки", home)
        status, role = self.request(query=urlencode({"role": SUPPORT}))
        self.assertEqual(status, "200 OK")
        self.assertIn("Active Listening", role)
        active = next(s for s in self.catalog[SUPPORT].skills if s.name == "Active Listening")
        status, page = self.request(method="POST", body=urlencode({"role": SUPPORT,
                                                                  "skill": active.key}))
        self.assertEqual(status, "200 OK")
        self.assertIn(f'value="{active.key}" checked', page)
        self.assertIn(f'max="{len(self.catalog[SUPPORT].skills)}" value="1"', page)
        self.assertLess(page.index('id="result"'), page.index('Что я уже умею'))
        self.assertIn(f"Не отмечено: {len(self.catalog[SUPPORT].skills) - 1}", page)

    def test_stage_changes_only_after_submit(self):
        _, role = self.request(query=urlencode({"role": SUPPORT}))
        self.assertIn('aria-current=step>02 Навыки', role)
        self.assertNotIn('id="result"', role)
        _, comparison = self.request(method="POST", body=urlencode({"role": SUPPORT}))
        self.assertIn('aria-current=step>03 Сверка', comparison)
        self.assertIn('id="result"', comparison)
        self.assertIn('@media (prefers-reduced-motion:no-preference)', comparison)
        self.assertNotIn('.gif', comparison)

    def test_role_lookup_has_a_not_found_result(self):
        status, page = self.request(query="role=unknown")
        self.assertEqual(status, "404 Not Found")
        self.assertIn("Вернуться к маршруту", page)
        self.assertIn("GEN–OS", page)

class ProgressTest(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory

        from genos_workspace.progress import ProgressStore

        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "progress.db"
        self.store = ProgressStore(self.path)
        self.catalog = load_catalog()
        self.app = create_app(self.catalog, self.store)

    def request(self, path="/", query="", values=None, cookie=""):
        env = {}
        setup_testing_defaults(env)
        raw = urlencode(values or {}, doseq=True).encode()
        env.update(PATH_INFO=path, QUERY_STRING=query, HTTP_COOKIE=cookie,
                   REQUEST_METHOD="POST" if values is not None else "GET",
                   CONTENT_LENGTH=str(len(raw)))
        env["wsgi.input"] = io.BytesIO(raw)
        response = []
        output = self.app(env, lambda status, headers: response.append((status, dict(headers))))
        status, headers = response[0]
        return status, headers, b"".join(output).decode()

    def save(self, picks, cookie="", role=SUPPORT):
        return self.request(values={"intent": "save", "role": role, "skill": picks}, cookie=cookie)

    def test_preserves_baseline_and_survives_reopening(self):
        from genos_workspace.progress import ProgressStore

        status, headers, _ = self.save([])
        self.assertEqual(status, "303 See Other")
        self.assertIn("#history-result", headers["Location"])
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        cookie = headers["Set-Cookie"].split(";")[0]
        first = next(s for s in self.catalog[SUPPORT].skills if s.name == "Active Listening")
        self.save([first.key, "not-in-catalog"], cookie)
        self.save([first.key], cookie)
        self.app = create_app(self.catalog, ProgressStore(self.path))
        _, _, page = self.request(query=urlencode({"role": SUPPORT}), cookie=cookie)
        self.assertIn("Было → стало", page)
        self.assertIn("<strong>0</strong> на старте → <strong>1</strong> сейчас", page)
        self.assertIn("Срезов: 2", page)
        _, _, journal = self.request("/history", cookie=cookie)
        self.assertIn('class="route-origin"', journal)
        self.assertIn('class="route-current"', journal)
        self.assertIn('y1="58" x2="92" y2="23"', journal)
        self.assertIn("ТЕКУЩИЙ СРЕЗ", journal)
        self.assertIn("Добавил отметки", page)
        self.assertNotIn("not-in-catalog", page)
        self.save([], cookie)
        _, _, page = self.request(query=urlencode({"role": SUPPORT}), cookie=cookie)
        self.assertIn("<strong>0</strong> на старте → <strong>0</strong> сейчас", page)
        self.assertIn("Срезов: 3", page)
        _, _, journal = self.request("/history", cookie=cookie)
        self.assertIn('y1="58" x2="92" y2="58"', journal)

    def test_history_belongs_to_browser_and_role(self):
        _, headers, _ = self.save([])
        cookie = headers["Set-Cookie"].split(";")[0]
        _, _, stranger = self.request("/history")
        self.assertIn("Пока нет срезов", stranger)
        self.save([], cookie, PROGRAMMERS)
        _, _, history = self.request("/history", cookie=cookie)
        self.assertIn("<h2>Computer User Support Specialists</h2>", history)
        self.assertIn('aria-label="Открыть маршрут: Computer User Support Specialists"', history)
        self.assertIn('class="route-current is-single"', history)
        self.assertNotIn('stroke-dasharray', history.split('<body>', 1)[1])
        self.assertIn('/?role=15-1232.00', history)
        self.assertIn("Computer Programmers", history)
        self.assertEqual(history.count("отправная точка"), 2)
        _, _, page = self.request(query=urlencode({"role": SUPPORT}), cookie=cookie)
        self.assertIn("Срезов: 1", page)


    def test_reusable_practice_and_journal(self):
        from genos_workspace.practice import CASES, PARTS, TITLE

        fields = {key: example for (key, *_), example in zip(PARTS, CASES["support"].examples)}
        status, _, _ = self.request("/practice", "case=support", values=fields)
        self.assertEqual(status, "422 Unprocessable Entity")
        fields["check"] = [key for key, *_ in PARTS]
        status, headers, _ = self.request("/practice", "case=support", values=fields)
        self.assertEqual(status, "303 See Other")
        cookie = headers["Set-Cookie"].split(";")[0]
        status, headers, _ = self.save([], cookie)
        self.assertEqual(status, "303 See Other")
        self.assertNotIn("Set-Cookie", headers)
        _, _, support = self.request("/practice", "case=support", cookie=cookie)
        _, _, design = self.request("/practice", "case=design", cookie=cookie)
        self.assertIn(TITLE, support)
        self.assertIn(TITLE, design)
        self.assertIn("не открывается отчёт", support)
        self.assertIn("Нужен современный баннер", design)
        self.assertIn("Попытка сохранена", support)
        self.assertNotIn("Попытка сохранена", design)
        _, _, history = self.request("/history", cookie=cookie)
        self.assertIn("Техподдержка", history)
        self.assertIn("отправная точка", history)
        self.assertIn("case=support&amp;attempt=1", history)
        _, _, older = self.request("/practice", "case=support&attempt=1", cookie=cookie)
        self.assertIn("Причина неизвестна", older)
        status, _, _ = self.request("/practice", "case=support&attempt=1")
        self.assertEqual(status, "404 Not Found")
        self.assertTrue(all(case.role in self.catalog for case in CASES.values()))


if __name__ == "__main__":
    unittest.main()


class ReferenceImportTest(unittest.TestCase):
    request = WorkspaceTest.request
    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory

        from genos_workspace.progress import ProgressStore
        from genos_workspace.reference import DIGCOMP_ARCHIVE, ESCO_ARCHIVE, Reference, rebuild

        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name) / "reference.sqlite3"
        cls.progress = Path(temp.name) / "progress.sqlite3"
        rebuild(cls.path, ARCHIVE, ESCO_ARCHIVE, DIGCOMP_ARCHIVE)
        cls.reference = Reference(cls.path)
        cls.catalog = cls.reference.onet_catalog()
        cls.app = staticmethod(create_app(cls.catalog, ProgressStore(cls.progress), cls.reference))

    def test_closed_hosted_pilot_gates_content_and_persists_across_restart(self):
        from hashlib import sha256
        from secrets import token_urlsafe
        from tempfile import TemporaryDirectory

        from genos_workspace.accounts import Accounts
        from genos_workspace.pilot import create_pilot
        from genos_workspace.progress import ProgressStore

        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            key = token_urlsafe(32)
            digest = sha256(key.encode("ascii")).hexdigest()
            origin = "https://genos.example"
            app = create_pilot(self.path, data, origin, "pilot-owner", digest)

            def request(path, *, query="", fields=None, cookie="", host="genos.example",
                        request_origin=origin):
                env = {}
                setup_testing_defaults(env)
                body = urlencode(fields or {}, doseq=True).encode()
                env.update(PATH_INFO=path, QUERY_STRING=query, HTTP_HOST=host, HTTP_ORIGIN=request_origin,
                           HTTP_COOKIE=cookie, REQUEST_METHOD="POST" if fields is not None else "GET",
                           CONTENT_TYPE="application/x-www-form-urlencoded", CONTENT_LENGTH=str(len(body)))
                env["wsgi.input"] = io.BytesIO(body)
                resp = []
                body = b"".join(app(env, lambda status, headers: resp.append((status, dict(headers))))).decode()
                return (*resp[0], body)

            self.assertEqual(request("/healthz", host="healthcheck.railway.app")[2], "ok")
            self.assertEqual(request("/account", host="unknown.example")[0], "404 Not Found")
            self.assertNotIn("Продолжить без входа", request("/account")[2])
            for protected in ("/", "/history", "/transfer", "/practice", "/esco", "/digital", "/skill-route", "/assets/genos-board.js"):
                anon = request(protected)
                self.assertEqual(anon[0], "303 See Other")
                self.assertTrue(anon[1]["Location"].startswith("/account?"))
            creds = {"login": "pilot-owner", "key": key}
            self.assertEqual(request("/account", fields=creds, request_origin="null")[0], "403 Forbidden")
            status, headers, _ = request("/account", fields=creds)
            self.assertEqual(status, "303 See Other")
            self.assertIn("Secure", headers["Set-Cookie"])
            self.assertTrue(headers["Set-Cookie"].startswith("__Host-genos_session="))
            cookie = headers["Set-Cookie"].split(";")[0]
            _, page_headers, page = request("/account", cookie=cookie)
            self.assertIn("script-src 'self'", page_headers["Content-Security-Policy"])
            self.assertIn('class="cab-sidebar"', page)
            self.assertIn('class="cab-footer"', page)
            self.assertIn('<script src="/assets/genos-board.js" defer></script>', page)
            code, asset_headers, asset = request("/assets/genos-board.js", cookie=cookie)
            self.assertEqual(code, "200 OK")
            self.assertTrue(asset_headers["Content-Type"].startswith("text/javascript"))
            self.assertIn("showModal", asset)
            self.assertEqual(request("/skill-route", query="track=design3d",
                                     fields={"start": "guided"}, cookie=cookie)[0], "303 See Other")
            app = create_pilot(self.path, data, origin, "pilot-owner", digest)
            self.assertIn('value="guided" aria-pressed="true"',
                          request("/skill-route", query="track=design3d", cookie=cookie)[2])
            auth = Accounts(ProgressStore(data / "progress.sqlite3"), origin)
            auth.revoke("pilot-owner")
            app = create_pilot(self.path, data, origin, "pilot-owner", digest)
            self.assertEqual(request("/account", fields=creds)[0], "401 Unauthorized")
            self.assertEqual(request("/skill-route", query="track=design3d", cookie=cookie)[0],
                             "303 See Other")
            with self.assertRaises(ValueError):
                create_pilot(self.path, data / "absent", origin, "pilot-owner", digest)
            with self.assertRaises(ValueError):
                create_pilot(self.path, data, "http://127.0.0.1:8080", "pilot-owner", digest)

    def test_actual_reference_import_and_repeat(self):
        import sqlite3
        from contextlib import closing

        from genos_workspace.reference import DIGCOMP_ARCHIVE, ESCO_ARCHIVE, rebuild

        size_and_time = (self.path.stat().st_size, self.path.stat().st_mtime_ns)
        rebuild(self.path, ARCHIVE, ESCO_ARCHIVE, DIGCOMP_ARCHIVE)
        self.assertEqual(size_and_time, (self.path.stat().st_size, self.path.stat().st_mtime_ns))
        counts = self.reference.counts()
        self.assertEqual(counts["Task Statements"], 18796)
        self.assertEqual(counts["Tasks to DWAs"], 23850)
        self.assertGreater(counts["Training and Experience"], 10000)
        self.assertGreater(counts["ESCO occupation"], 2900)
        self.assertGreater(counts["ESCO skill"], 13000)
        self.assertGreater(counts["ESCO links"], 100000)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone(), ("ok",))
            self.assertEqual(dict(db.execute("SELECT source,version FROM edition")),
                             {"onet": "30.3", "esco": "1.2.1", "digcomp": "3.0 / 2025-11-24"})
            self.assertEqual(db.execute("SELECT count(*) FROM esco_relation r "
                                        "LEFT JOIN esco_concept c ON c.uri=r.skill_uri "
                                        "WHERE c.uri IS NULL").fetchone(), (0,))

    def test_broken_rebuild_preserves_previous_catalogue_and_progress(self):
        from zipfile import ZipFile

        from genos_workspace.reference import rebuild

        failed = self.path.with_suffix(".zip")
        with ZipFile(failed, "w") as archive:
            archive.writestr("Occupation Data.txt", "not a supported export")
        before = self.path.stat().st_mtime_ns
        with self.assertRaises(ValueError):
            rebuild(self.path, failed)
        self.assertEqual(self.path.stat().st_mtime_ns, before)
        with self.assertRaisesRegex(ValueError, "not owned"):
            rebuild(self.progress, ARCHIVE)
        self.assertEqual(self.reference.counts()["Task Statements"], 18796)

    def test_workplace_tasks_and_curated_practice_source(self):
        _, profession = self.request(query=urlencode({"role": SUPPORT}))
        self.assertIn("Рабочие задачи O*NET", profession)
        self.assertIn("Почему это упражнение", profession)
        self.assertIn("O*NET 1282", profession)
        status, tasks = self.request(path="/tasks", query=urlencode({"role": SUPPORT, "lang": "en"}))
        self.assertEqual(status, "200 OK")
        self.assertIn("Answer user inquiries", tasks)
        _, first = self.request(path="/tasks", query=urlencode({"role": "11-1011.00"}))
        self.assertIn("Следующие задачи", first)
        _, later = self.request(path="/tasks", query=urlencode({"role": "11-1011.00", "offset": 20}))
        self.assertIn('<ol start="21">', later)
        self.assertEqual(self.reference.tasks("27-1024.00", "305")[0]["Task ID"], "305")

    def test_esco_ukrainian_search_and_role(self):
        status, results = self.request(path="/esco", query=urlencode({"q": "лікар"}))
        self.assertEqual(status, "200 OK")
        self.assertIn("role=esco%3A", results)
        key, _, _ = self.reference.esco_search("лікар")[0]
        status, role = self.request(query=urlencode({"role": f"esco:{key}"}))
        self.assertEqual(status, "200 OK")
        self.assertIn("ESCO 1.2.1", role)
        self.assertIn("· основной", role)
        self.assertNotIn("Рабочие задачи O*NET", role)

    def test_digcomp_real_outcomes_by_competence(self):
        counts = self.reference.counts()
        self.assertEqual(counts["DigComp Competence"], 21)
        self.assertEqual(counts["DigComp LearningOutcome"], 523)
        status, index = self.request(path="/digital", query="lang=en")
        self.assertEqual(status, "200 OK")
        self.assertIn("Browsing, searching and filtering information", index)
        status, details = self.request(path="/digital", query=urlencode({"competence": "Competence/1.1"}))
        self.assertEqual(status, "200 OK")
        self.assertIn("Базовый", details)
        self.assertIn("преимущества разных инструментов", details)
        self.assertEqual(self.request(path="/digital", query="competence=unknown")[0], "404 Not Found")


class LanguageTest(unittest.TestCase):
    setUp = ProgressTest.setUp
    request = ProgressTest.request
    def test_switch_language_preserves_saved_route_and_query(self):
        status, headers, _ = self.request(query=urlencode({"role": SUPPORT, "lang": "uk"}))
        self.assertEqual(status, "200 OK")
        self.assertEqual(headers["Content-Language"], "uk")
        language = headers["Set-Cookie"].split(";")[0]
        status, headers, page = self.request(query=urlencode({"role": SUPPORT}), cookie=language)
        self.assertIn('<html lang="uk">', page)
        self.assertIn("Що я вже вмію", page)
        self.assertIn(f"role={SUPPORT}&amp;lang=ru", page)
        self.assertEqual(headers["Content-Language"], "uk")
        skill = next(s.key for s in self.catalog[SUPPORT].skills if s.name == "Active Listening")
        status, headers, _ = self.request(values={"role": SUPPORT, "skill": skill, "intent": "save"}, cookie=language)
        self.assertEqual(status, "303 See Other")
        profile = headers["Set-Cookie"].split(";")[0]
        status, headers, page = self.request("/history", "lang=ru", cookie=f"{language}; {profile}")
        self.assertEqual(headers["Content-Language"], "ru")
        self.assertIn("СОХРАНЁННЫЙ МАРШРУТ", page)
        self.assertIn("Computer User Support Specialists", page)

    def test_practice_and_error_copy_are_localized(self):
        _, headers, page = self.request("/practice", "lang=uk&case=design")
        self.assertEqual(headers["Content-Language"], "uk")
        self.assertIn("Потрібен сучасний банер", page)
        self.assertIn("Постав одне уточнювальне запитання", page)
        self.assertIn("case=design&amp;lang=en", page)
        status, headers, page = self.request("/missing", "lang=en")
        self.assertEqual(status, "404 Not Found")
        self.assertEqual(headers["Content-Language"], "en")
        self.assertIn("Page not found", page)

    def test_browser_choice_and_invalid_locale(self):
        from genos_workspace.i18n import localize_request

        def check(environ, respond):
            respond("200 OK", [])
            return [b""]
        response = []
        localize_request(check)({
            "PATH_INFO": "/", "HTTP_ACCEPT_LANGUAGE": "fr-FR,en;q=0.5,uk-UA;q=0.8",
            "QUERY_STRING": "lang=invalid"
        }, lambda status, headers: response.extend(headers))
        self.assertIn(("Content-Language", "uk"), response)
        self.assertFalse(any(k == "Set-Cookie" for k, _ in response))


class PersonalRouteTest(unittest.TestCase):
    setUp = ProgressTest.setUp
    request = ProgressTest.request

    def submit(self, case, cookie):
        return self.request("/practice", urlencode({"case": case}), values={
            "fact": "Ошибка видна при выполнении задачи.",
            "question": "Когда именно ошибка появилась впервые?",
            "reply": "Уточню факты и сообщу, что проверить дальше.",
            "check": ["fact", "question", "reply"],
        }, cookie=cookie)

    def test_full_route_with_evidence_and_saved_branch(self):
        status, _, page = self.request("/route")
        self.assertEqual(status, "200 OK")
        self.assertIn("Отметить навыки на старте", page)
        self.assertNotIn("Твой уточняющий вопрос:", page)
        self.assertEqual(self.submit("support-transfer", "")[0], "409 Conflict")
        self.assertEqual(self.request("/route", values={"direction": "support-diagnostics"})[0], "409 Conflict")
        _, headers, _ = self.request(values={"role": SUPPORT, "intent": "save"})
        cookie = headers["Set-Cookie"].split(";")[0]
        self.assertEqual(self.submit("support", cookie)[0], "303 See Other")
        _, _, at_transfer = self.request("/route", cookie=cookie)
        self.assertIn("Ответить на новый запрос", at_transfer)
        self.assertIn("Когда именно ошибка появилась впервые?", at_transfer)
        _, _, transfer = self.request("/practice", "case=support-transfer", cookie=cookie)
        self.assertNotIn("Посмотреть пример ответа", transfer)
        self.assertEqual(self.submit("support-transfer", cookie)[0], "303 See Other")
        _, _, at_choice = self.request("/route", cookie=cookie)
        self.assertIn("Сравни два ответа", at_choice)
        self.assertIn('value="support-diagnostics"', at_choice)
        self.assertEqual(self.submit("support-diagnostics", cookie)[0], "409 Conflict")
        self.assertEqual(self.request("/route", values={"direction": "support-diagnostics"}, cookie=cookie)[0],
                         "303 See Other")
        self.assertEqual(self.submit("support-diagnostics", cookie)[0], "303 See Other")
        self.assertEqual(self.request("/route", values={"direction": "support-communication"}, cookie=cookie)[0],
                         "303 See Other")
        _, _, switched = self.request("/route", "lang=uk", cookie=cookie)
        self.assertIn("Тут видно твої дії", switched)
        self.assertIn('value="support-communication" disabled', switched)
        self.assertIn("Спробу збережено", switched)
        self.assertEqual(self.request("/practice", "case=support-diagnostics", cookie=cookie)[0], "200 OK")

    def test_other_browser_does_not_see_evidence(self):
        _, headers, _ = self.request(values={"role": SUPPORT, "intent": "save"})
        cookie = headers["Set-Cookie"].split(";")[0]
        self.submit("support", cookie)
        _, _, page = self.request("/route", "lang=en")
        self.assertIn("Mark my starting skills", page)
        self.assertNotIn("Когда именно ошибка появилась впервые?", page)
        self.assertEqual(self.request("/practice", "case=support-transfer", cookie="")[0], "409 Conflict")
        self.assertEqual(self.request("/route", values={"direction": "unknown"}, cookie=cookie)[0],
                         "400 Bad Request")


class PersonalMapTest(unittest.TestCase):
    setUp = ProgressTest.setUp
    request = ProgressTest.request

    def test_nodes_follow_saved_progress_and_choice(self):
        from genos_workspace.route import ROUTE_KEY

        _, _, start = self.request("/route")
        self.assertIn('data-node="baseline" class="graph-node is-next" href="#route-baseline"', start)
        self.assertIn('data-node="support-transfer" class="graph-node is-locked" aria-disabled="true"', start)
        token = self.store.save(None, SUPPORT, [])
        cookie = f"genos_local_profile={token}"
        _, _, first = self.request("/route", cookie=cookie)
        self.assertIn('data-node="support" class="graph-node is-next" href="#route-next"', first)
        self.store.save_attempt(token, "support", ["Факт", 'Первый вопрос <img src=x>', "Ответ"])
        self.store.save_attempt(token, "support-transfer", ["Факт", "Новый вопрос", "Ответ"])
        _, _, choice = self.request("/route", cookie=cookie)
        self.assertIn('data-node="support-transfer" class="graph-node is-done" href="#route-compare"', choice)
        self.assertIn('data-node="support-diagnostics" class="graph-node is-available" href="#route-choice"', choice)
        self.assertIn("<blockquote>Первый вопрос &lt;img src=x&gt;</blockquote>", choice)
        self.assertIn("<blockquote>Новый вопрос</blockquote>", choice)
        self.assertNotIn('<img src=x>', choice)
        self.store.save_route_choice(token, ROUTE_KEY, "support-communication")
        _, _, chosen = self.request("/route", "lang=en", cookie=cookie)
        self.assertIn('data-node="support-communication" class="graph-node is-next" href="#route-next"', chosen)
        self.assertIn('aria-label="Communication: Current step" aria-current="step"', chosen)
        self.assertIn('id="route-next"', chosen)
        self.assertIn('id="route-choice"', chosen)
        self.assertIn("Map legend", chosen)
        self.assertIn("<summary>See the connections</summary>", chosen)
        self.assertIn("Professional skill", chosen)
        self.assertIn("Soft skill", chosen)
        self.assertIn("Values", chosen)
        self.assertIn('href="#route-compare">See how my question changed', chosen)
        self.assertNotIn('aria-label="Communication: Locked"', chosen)


class ChapterRouteTest(unittest.TestCase):
    setUp = ProgressTest.setUp
    request = ProgressTest.request
    submit = PersonalRouteTest.submit

    def test_complete_chapter_route_requires_saved_evidence(self):
        from genos_workspace.route import ADVANCED, ROUTE_KEY, route_state

        token = self.store.save(None, SUPPORT, [])
        cookie = f"genos_local_profile={token}"
        self.assertEqual(self.submit("support", cookie)[0], "303 See Other")
        self.assertEqual(self.submit("support-transfer", cookie)[0], "303 See Other")
        self.assertEqual(self.submit(ADVANCED[0], cookie)[0], "409 Conflict")
        self.store.save_route_choice(token, ROUTE_KEY, "support-communication")
        self.assertEqual(self.submit(ADVANCED[0], cookie)[0], "409 Conflict")
        self.assertEqual(self.submit("support-communication", cookie)[0], "303 See Other")
        self.store.save_route_choice(token, ROUTE_KEY, "support-diagnostics")
        self.assertEqual(route_state(self.store, token).next_case, ADVANCED[0])
        for idx, case in enumerate(ADVANCED):
            with self.subTest(case=case):
                _, _, page = self.request("/route", cookie=cookie)
                self.assertIn(f'data-chapter-step="{case}" class="is-next"', page)
                if idx + 1 < len(ADVANCED):
                    self.assertEqual(self.submit(ADVANCED[idx + 1], cookie)[0], "409 Conflict")
                self.assertEqual(self.submit(case, cookie)[0], "303 See Other")
        _, _, done = self.request("/route", "lang=en", cookie=cookie)
        self.assertIn('value="9" max="9"', done)
        self.assertIn("From first question to final report", done)
        self.assertIsNone(route_state(self.store, token).next_case)
        self.assertEqual(self.submit(ADVANCED[-1], "")[0], "409 Conflict")

    def test_missing_self_check_does_not_unlock_next_chapter_step(self):
        from genos_workspace.route import ADVANCED, ROUTE_KEY

        token = self.store.save(None, SUPPORT, [])
        cookie = f"genos_local_profile={token}"
        for case in ("support", "support-transfer"):
            self.assertEqual(self.submit(case, cookie)[0], "303 See Other")
        self.store.save_route_choice(token, ROUTE_KEY, "support-diagnostics")
        self.submit("support-diagnostics", cookie)
        _, _, form = self.request("/practice", f"case={ADVANCED[0]}&lang=uk", cookie=cookie)
        self.assertIn("Визнач масштаб збою", form)
        self.assertIn("Відокрем підтверджений масштаб", form)
        status, _, _ = self.request("/practice", f"case={ADVANCED[0]}", values={
            "fact": "Факти зібрані.", "question": "Який розмір файлу?", "reply": "Перевіримо разом.",
            "check": ["fact", "question"],
        }, cookie=cookie)
        self.assertEqual(status, "422 Unprocessable Entity")
        self.assertEqual(self.submit(ADVANCED[1], cookie)[0], "409 Conflict")


class CrossProfessionTest(unittest.TestCase):
    setUp = ProgressTest.setUp
    request = ProgressTest.request
    submit = PersonalRouteTest.submit

    def test_routes_share_a_skill_but_not_unlock_conditions(self):
        from genos_workspace.transfer import CASES_BY_TRACK

        design_first, design_next = CASES_BY_TRACK["design3d"]
        clinic_first, clinic_next = CASES_BY_TRACK["clinic-admin"]
        status, _, page = self.request("/transfer", "lang=en")
        self.assertEqual(status, "200 OK")
        self.assertIn("One skill. Two professions.", page)
        self.assertIn("LIFECOMP · S2", page)
        self.assertIn("Scene handoff record", page)
        self.assertIn("Front-desk handover note", page)
        self.assertEqual(self.submit(design_next, "")[0], "409 Conflict")
        self.assertEqual(self.submit(clinic_next, "")[0], "409 Conflict")

        status, headers, _ = self.submit(design_first, "")
        self.assertEqual(status, "303 See Other")
        cookie = headers["Set-Cookie"].split(";")[0]
        self.assertEqual(self.request("/practice", f"case={design_next}", cookie=cookie)[0], "200 OK")
        self.assertEqual(self.submit(clinic_next, cookie)[0], "409 Conflict")
        self.assertEqual(self.submit(design_next, cookie)[0], "303 See Other")
        self.assertEqual(self.submit(clinic_first, cookie)[0], "303 See Other")
        self.assertEqual(self.submit(clinic_next, cookie)[0], "303 See Other")

        _, _, done = self.request("/transfer", cookie=cookie)
        self.assertEqual(done.count('class="transfer-result"'), 2)
        self.assertIn('href="/history"', done)
        _, _, outsider = self.request("/transfer", cookie="")
        self.assertNotIn('class="transfer-result"', outsider)
        self.assertEqual(self.request("/practice", f"case={clinic_next}", cookie="")[0], "409 Conflict")
        _, _, history = self.request("/history", cookie=cookie)
        self.assertIn(design_first, history)
        self.assertIn(clinic_next, history)

    def test_scenario_specific_rubric_localization_and_escaped_evidence(self):
        from genos_workspace.transfer import CASES_BY_TRACK

        first, last = CASES_BY_TRACK["clinic-admin"]
        _, _, exercise = self.request("/practice", f"case={first}&lang=uk")
        self.assertIn("Підтверджені адміністративні факти", exercise)
        self.assertIn("Не вводь дані пацієнтів", exercise)
        self.assertNotIn("scene_v03", exercise)
        status, headers, _ = self.submit(first, "")
        self.assertEqual(status, "303 See Other")
        cookie = headers["Set-Cookie"].split(";")[0]
        data = {"fact": "<img src=x> сохранённый результат", "question": "Назначена проверка у администратора.",
                "reply": "Количество ещё не успели проверить.", "check": ["fact", "question"]}
        self.assertEqual(self.request("/practice", f"case={last}", values=data, cookie=cookie)[0],
                         "422 Unprocessable Entity")
        _, _, page = self.request("/transfer", cookie=cookie)
        self.assertNotIn('class="transfer-result"', page)
        data["check"].append("reply")
        self.assertEqual(self.request("/practice", f"case={last}", values=data, cookie=cookie)[0], "303 See Other")
        _, _, page = self.request("/transfer", cookie=cookie)
        self.assertNotIn("<img src=x>", page)
        self.assertIn("&lt;img src=x&gt;", page)


class DesignPersonalizationTest(unittest.TestCase):
    setUp = ProgressTest.setUp
    request = ProgressTest.request
    submit = PersonalRouteTest.submit

    def choose(self, level):
        status, headers, _ = self.request("/design-route", values={"start": level})
        self.assertEqual(status, "303 See Other")
        return headers["Set-Cookie"].split(";")[0]

    def test_two_profiles_get_different_exercises_without_unlocking_revision(self):
        from genos_workspace.skill_route import ROUTES

        DRAFT, REVISION = ROUTES["design3d"].draft, ROUTES["design3d"].revision

        guided = self.choose("guided")
        experienced = self.choose("challenge")
        self.assertNotEqual(guided, experienced)
        self.assertEqual(self.request("/design-route", values={"next": "team"}, cookie=guided)[0],
                         "409 Conflict")
        self.assertEqual(self.request("/design-route", values={"start": "invented"})[0], "400 Bad Request")
        self.assertEqual(self.request("/design-route", values={"start": "challenge", "next": "team"})[0],
                         "400 Bad Request")
        for profile in (guided, experienced):
            self.assertEqual(self.submit(REVISION, profile)[0], "409 Conflict")
        beginner = self.request("/practice", f"case={DRAFT}&lang=en", cookie=guided)[2]
        expert = self.request("/practice", f"case={DRAFT}&lang=uk", cookie=experienced)[2]
        self.assertIn("Write down the working file and version", beginner)
        self.assertNotIn("scene_v02", beginner)
        self.assertIn("Додаткова умова", expert)
        self.assertIn("scene_v02", expert)
        # A person can change their recommendation before saving any work.
        status, headers, _ = self.request("/design-route", values={"start": "guided"}, cookie=experienced)
        self.assertEqual(status, "303 See Other")
        self.assertNotIn("Set-Cookie", headers)
        after = self.request("/practice", f"case={DRAFT}", cookie=experienced)[2]
        self.assertNotIn("scene_v02", after)

    def test_comparison_and_followup_are_private_and_prior_work_is_preserved(self):
        from genos_workspace.skill_route import ROUTES

        DRAFT, REVISION = ROUTES["design3d"].draft, ROUTES["design3d"].revision

        cookie = self.choose("challenge")
        answers = {"fact": 'Рабочая v03 <img src=x>', "question": "Коллега проверит текстуры.",
                   "reply": "Текстуры ещё не подтверждены.", "check": ["fact", "question", "reply"]}
        self.assertEqual(self.request("/practice", f"case={DRAFT}", values=answers, cookie=cookie)[0],
                         "303 See Other")
        self.assertEqual(self.request("/design-route", values={"start": "guided"}, cookie=cookie)[0],
                         "409 Conflict")
        revision = self.request("/practice", f"case={REVISION}", cookie=cookie)[2]
        self.assertIn("Рабочая v03 &lt;img src=x&gt;", revision)
        answers["fact"] = "Рабочая v04, текстуры по новой ссылке."
        self.assertEqual(self.request("/practice", f"case={REVISION}", values=answers, cookie=cookie)[0],
                         "303 See Other")
        self.assertEqual(self.request("/design-route", values={"next": "quality"}, cookie=cookie)[0],
                         "303 See Other")
        self.assertEqual(self.request("/design-route", values={"next": "team"}, cookie=cookie)[0],
                         "303 See Other")
        body = self.request("/design-route", cookie=cookie)[2]
        for fragment in ("Рабочая v03 &lt;img src=x&gt;", "Рабочая v04", 'value="team" aria-pressed="true"',
                         "Перепиши итог в три строки"):
            self.assertIn(fragment, body)
        self.assertNotIn("<img src=x>", body)
        update = self.request("/practice", f"case={REVISION}", cookie=cookie)[2]
        self.assertIn('required>Рабочая v04', update)
        self.assertIn('id="practice-brief"', update)
        self.assertNotIn("Рабочая v04", self.request("/design-route")[2])
        existing = self.store.save_attempt(None, DRAFT, ["Старая версия", "Следующий шаг", "Открытый вопрос"])
        self.assertIn("Открыть обновление",
                      self.request("/design-route", cookie=f"genos_local_profile={existing}")[2])


class SharedSkillRouteTest(unittest.TestCase):
    setUp = ProgressTest.setUp
    request = ProgressTest.request
    submit = PersonalRouteTest.submit

    def test_one_browser_can_use_both_routes_without_mixing_progress(self):
        from genos_workspace.skill_route import ROUTES

        design, clinic = ROUTES["design3d"], ROUTES["clinic-admin"]
        _, _, links = self.request("/transfer", "lang=en")
        for route in (design, clinic):
            self.assertIn(route.url, links)
        self.assertEqual(self.request("/skill-route", "track=unknown")[0], "404 Not Found")
        status, headers, _ = self.request("/design-route", values={"start": "guided"})
        self.assertEqual(status, "303 See Other")
        self.assertEqual(headers["Location"], design.url)
        cookie = headers["Set-Cookie"].split(";")[0]
        self.assertEqual(self.request("/skill-route", "track=clinic-admin&lang=uk",
                                      values={"start": "challenge"}, cookie=cookie)[0], "303 See Other")
        self.assertIn("Уже передаю смены", self.request("/skill-route", "track=clinic-admin", cookie=cookie)[2])
        design_form = self.request("/practice", f"case={design.draft}&lang=en", cookie=cookie)[2]
        self.assertIn("Write down the working file and version", design_form)
        clinic_form = self.request("/practice", f"case={clinic.draft}&lang=uk", cookie=cookie)[2]
        self.assertIn("господарська служба ще не відповіла", clinic_form)
        self.assertNotIn("scene_v03", clinic_form)
        self.assertIn("/skill-route?track=clinic-admin&amp;lang=en",
                      self.request("/skill-route", "track=clinic-admin&lang=uk", cookie=cookie)[2])
        self.assertEqual(self.submit(design.draft, cookie)[0], "303 See Other")
        self.assertEqual(self.submit(design.revision, cookie)[0], "303 See Other")
        self.assertEqual(self.submit(clinic.revision, cookie)[0], "409 Conflict")
        self.assertEqual(self.request("/skill-route", "track=clinic-admin",
                                      values={"next": "quality"}, cookie=cookie)[0], "409 Conflict")
        self.assertEqual(self.submit(clinic.draft, cookie)[0], "303 See Other")
        self.assertEqual(self.submit(clinic.revision, cookie)[0], "303 See Other")
        self.assertEqual(self.request("/skill-route", "track=clinic-admin",
                                      values={"next": "quality"}, cookie=cookie)[0], "303 See Other")
        _, _, clinic_done = self.request("/skill-route", "track=clinic-admin&lang=en", cookie=cookie)
        self.assertIn("who counts the boxes", clinic_done)
        self.assertIn("What changed in your work", clinic_done)
        self.assertNotIn("who counts the boxes", self.request("/design-route", "lang=en", cookie=cookie)[2])
        self.assertNotIn("What changed in your work",
                         self.request("/skill-route", "track=clinic-admin&lang=en")[2])

    def test_configuration_is_checked_before_runtime(self):
        import json
        from genos_workspace.skill_route import ROUTES, load_routes

        config = self.path.parent / "route-test.json"
        row = {"goal": "Цель", "eyebrow": "GEN–OS", "start": {"a": ["А", "Б", "В"], "b": ["Г", "Д", "Е"]},
               "next": {"a": ["А", "Б"], "b": ["В", "Г"]}}
        config.write_text(json.dumps({"clinic-admin": row}), encoding="utf-8")
        routes = load_routes(config)
        self.assertEqual(routes["clinic-admin"].revision, ROUTES["clinic-admin"].revision)
        for invalid in ({"unknown": row}, {"clinic-admin": {**row, "goal": ""}},
                        {"clinic-admin": {**row, "start": {"x": ["x"]}}}):
            config.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_routes(config)


class LearningResourcesTest(unittest.TestCase):
    setUp = ProgressTest.setUp
    request = ProgressTest.request

    def test_resources_follow_the_available_practice_and_actual_language(self):
        _, _, route = self.request("/skill-route", "track=design3d")
        self.assertNotIn("#study-for-practice", route)
        status, headers, _ = self.request("/skill-route", "track=design3d", values={"start": "guided"})
        self.assertEqual(status, "303 See Other")
        cookie = headers["Set-Cookie"].split(";")[0]
        self.assertIn("case=handoff-design3d-draft#study-for-practice",
                      self.request("/skill-route", "track=design3d", cookie=cookie)[2])
        status, headers, uk = self.request("/practice", "case=handoff-design3d-draft&lang=uk", cookie=cookie)
        self.assertEqual(status, "200 OK")
        self.assertIn("Що переглянути перед завданням", uk)
        self.assertIn("manual/uk/latest/files/blend/packed_data.html", uk)
        self.assertIn('hreflang="uk" target="_blank" rel="noopener noreferrer"', uk)
        self.assertNotIn("open.edu", uk)
        self.assertNotIn("genos_local_profile=", headers.get("Set-Cookie", ""))
        status, _, locked = self.request("/practice", "case=handoff-clinic-admin-update", cookie=cookie)
        self.assertEqual(status, "409 Conflict")
        self.assertNotIn("open.edu", locked)
        self.assertEqual(self.store.attempts(cookie.split("=", 1)[1]), ())

    def test_openlearn_is_optional_and_not_a_course_completion(self):
        saved = {"fact": "Коробки получены, сверки не было", "question": "Коллега уточнит количество",
                 "reply": "До сверки не закрываю задачу", "check": ["fact", "question", "reply"]}
        status, headers, _ = self.request("/practice", "case=handoff-clinic-admin-draft", values=saved)
        self.assertEqual(status, "303 See Other")
        cookie = headers["Set-Cookie"].split(";")[0]
        status, _, page = self.request("/practice", "case=handoff-clinic-admin-update&lang=uk", cookie=cookie)
        self.assertEqual(status, "200 OK")
        self.assertIn("OpenLearn", page)
        self.assertIn("Розділ курсу · Англійською", page)
        self.assertIn("id=87008&amp;section=3", page)
        self.assertEqual(self.request("/practice", "case=handoff-clinic-admin-update",
                                      values=saved, cookie=cookie)[0], "303 See Other")
        attempts = self.store.attempts(cookie.split("=", 1)[1])
        self.assertEqual([a.case for a in attempts],
                         ["handoff-clinic-admin-draft", "handoff-clinic-admin-update"])

    def test_catalogue_is_connected_to_cases_and_uses_https_links(self):
        import json

        from genos_workspace.learning import RECOMMENDATIONS, load
        from genos_workspace.practice import CASES

        from genos_workspace.work_practice import CASES as WORK_CASES

        self.assertTrue(RECOMMENDATIONS.keys() <= CASES.keys() | WORK_CASES.keys())
        config = self.path.with_suffix(".json")
        for bad in ("javascript:alert(1)", "//example.org/page",
                    "https://official.example@other.example/page", "https://example.org/\\page"):
            config.write_text(json.dumps({
                "resources": {"item": {"title": "test", "provider": "test", "kind": "guide", "links": {"en": bad}}},
                "practices": {},
            }), encoding="utf-8")
            with self.assertRaises(ValueError):
                load(config)


class ClosedAccountsTest(unittest.TestCase):
    setUp = ProgressTest.setUp

    def request(self, path, query="", values=None, cookie="", *, origin="http://127.0.0.1:8090"):
        from genos_workspace.__main__ import create_app

        app = create_app(self.catalog, self.store, account_origin="http://127.0.0.1:8090")
        env = {}
        setup_testing_defaults(env)
        payload = urlencode(values or {}, doseq=True).encode()
        env.update(PATH_INFO=path, QUERY_STRING=query, HTTP_COOKIE=cookie, HTTP_ORIGIN=origin,
                   REQUEST_METHOD="POST" if values is not None else "GET",
                   CONTENT_TYPE="application/x-www-form-urlencoded", CONTENT_LENGTH=str(len(payload)))
        env["wsgi.input"] = io.BytesIO(payload)
        response = []
        body = b"".join(app(env, lambda status, headers: response.append((status, headers)))).decode()
        status, headers = response[0]
        return status, headers, body

    def auth(self):
        from genos_workspace.accounts import Accounts

        return Accounts(self.store, "http://127.0.0.1:8090")

    def sign_in(self, login, key, **kwargs):
        status, headers, _ = self.request("/account", values={"login": login, "key": key}, **kwargs)
        self.assertEqual(status, "303 See Other")
        return next(value.split(";")[0] for name, value in headers
                    if name == "Set-Cookie" and value.startswith("genos_session="))

    def test_two_devices_share_work_only_after_login_and_logout_is_local(self):
        auth = self.auth()
        key = auth.issue("learner")
        first = self.sign_in("learner", key)
        second = self.sign_in("learner", key)
        stranger = self.sign_in("other", auth.issue("other"))
        self.assertNotEqual(first, second)
        self.request("/skill-route", "track=design3d", values={"start": "guided"}, cookie=first)
        self.request("/skill-route", "track=design3d", cookie=first)
        form = {"fact": "Только моя первая сцена", "question": "Коллега проверит текстуры",
                "reply": "Рендер не был проверен", "check": ["fact", "question", "reply"]}
        self.assertEqual(self.request("/practice", "case=handoff-design3d-draft", values=form, cookie=first)[0],
                         "303 See Other")
        self.assertIn("/skill-route?track=design3d", self.request("/account", cookie=second)[2])
        for cookie in (first, second):
            result = self.request("/practice", "case=handoff-design3d-draft", cookie=cookie)[2]
            self.assertIn("Только моя первая сцена", result)
            route = self.request("/skill-route", "track=design3d", cookie=cookie)[2]
            self.assertIn("Открыть обновление", route)
            self.assertIn("Прогресс сохранён в аккаунте", route)
        for cookie in ("", stranger):
            self.assertNotIn("Только моя первая сцена",
                             self.request("/practice", "case=handoff-design3d-draft", cookie=cookie)[2])
            self.assertEqual(self.request("/practice", "case=handoff-design3d-update", cookie=cookie)[0],
                             "409 Conflict")
        self.assertEqual(self.request("/logout", cookie=first)[0], "405 Method Not Allowed")
        self.request("/logout", values={}, cookie=first)
        self.assertIn("Войти в GEN-OS", self.request("/account", cookie=first)[2])
        self.assertIn("Мой аккаунт", self.request("/account", cookie=second)[2])

    def test_origin_session_revocation_and_non_overwriting_move(self):
        auth = self.auth()
        key = auth.issue("learner")
        with self.assertRaises(ValueError):
            auth.issue("learner")
        fields = {"login": "learner", "key": key, "move": "1"}
        for origin in ("", "null", "https://other.test"):
            self.assertEqual(self.request("/account", values=fields, origin=origin)[0], "403 Forbidden")
        token = self.store.save_attempt(None, "design", ["Мои местные данные", "Уточнение", "Следующий шаг"])
        guest = f"genos_local_profile={token}"
        status, headers, _ = self.request("/account", values=fields, cookie=guest)
        self.assertEqual(status, "303 See Other")
        self.assertTrue(any(name == "Set-Cookie" and value.startswith("genos_local_profile=;")
                            for name, value in headers))
        self.assertEqual(self.store.attempts(token), ())
        second_guest = self.store.save_attempt(None, "design", ["Не перезаписывать", "Уточнение", "Следующий шаг"])
        self.assertEqual(self.request("/account", values=fields, cookie="genos_local_profile="+second_guest)[0],
                         "409 Conflict")
        self.assertTrue(self.store.attempts(second_guest))
        current = self.sign_in("learner", key)
        key_replaced = auth.issue("learner", replace=True)
        self.assertIn("Войти в GEN-OS", self.request("/account", cookie=current)[2])
        self.assertEqual(self.request("/account", values=fields)[0], "401 Unauthorized")
        recovered = self.sign_in("learner", key_replaced)
        self.assertIn("Мои местные данные", self.request("/practice", "case=design", cookie=recovered)[2])
        auth.revoke("learner")
        self.assertIn("Войти в GEN-OS", self.request("/account", cookie=recovered)[2])
        self.assertEqual(self.request("/account", values={"login": "learner", "key": key_replaced})[0],
                         "401 Unauthorized")

    def test_disabled_by_default_and_https_cookie_namespace(self):
        from genos_workspace.accounts import Accounts

        self.assertEqual(ProgressTest.request(self, "/account")[0], "404 Not Found")
        with self.assertRaises(ValueError):
            Accounts(self.store, "http://genos.example")
        auth = Accounts(self.store, "https://genos.example")
        cookie = auth.cookie("test")
        self.assertTrue(cookie.startswith("__Host-genos_session="))
        for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, cookie)
