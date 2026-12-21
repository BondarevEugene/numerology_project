"""Closed-pilot personal course tracking."""

from io import BytesIO
from types import SimpleNamespace
from urllib.parse import urlencode

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from genos_workspace.course_progress import PATH, read_summary, render, serve, submit
from genos_workspace.progress import AccountProfile, ProgressStore
from genos_workspace.start_corner import _token


def form(**overrides):
    data = {"action": "add", "name": "Course", "status": "in_progress", "total": "5", "finished": "2"}
    return {key: [value] for key, value in (data | overrides).items()}


class CourseProgressTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = ProgressStore(Path(directory.name) / "courses.sqlite")

    def test_summary_update_delete_and_escape(self):
        store = self.store
        alice = AccountProfile("alice")
        bob = AccountProfile("bob")
        submit(store, alice, form(name='Course <script> "quoted"'))
        assert read_summary(store, alice) == {"total": 1, "not_started": 0, "in_progress": 1, "completed": 0}
        html = render(store, alice, csrf="test")
        assert "<script>" not in html and "&lt;script&gt;" in html and "2/5" in html and "Осталось: 3" in html
        assert '<time datetime="' in html
        submit(store, bob, form(action="edit", course="1", name="intrusion"))
        submit(store, bob, {"action": ["delete"], "course": ["1"], "confirm": ["yes"]})
        assert "intrusion" not in render(store, alice, csrf="test")
        assert read_summary(store, bob)["total"] == 0
        submit(store, alice, form(action="edit", course="1", status="completed", finished="5"))
        assert read_summary(store, alice)["completed"] == 1
        with self.assertRaises(ValueError):
            submit(store, alice, {"action": ["delete"], "course": ["1"]})
        assert read_summary(store, alice)["total"] == 1
        submit(store, alice, {"action": ["delete"], "course": ["1"], "confirm": ["yes"]})
        assert read_summary(store, alice)["total"] == 0
        with self.assertRaises(ValueError):
            read_summary(store, "anonymous")


    def test_reject_inconsistent_values(self):
        for overrides in [
            {"total": "0"}, {"total": "1", "finished": "2"}, {"finished": "-1"},
            {"name": "A" * 121}, {"name": "New\nLine"}, {"status": "other"},
            {"status": "completed", "finished": "3"}, {"status": "not_started", "finished": "1"},
        ]:
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                submit(self.store, AccountProfile("owner"), form(**overrides))


    def test_unknown_total_does_not_invent_remaining(self):
        store = self.store
        user = AccountProfile("owner")
        submit(store, user, form(total="", finished="2"))
        html = render(store, user, csrf="test")
        assert "Всего неизвестно" in html and "Осталось:" not in html and "Уроков пройдено: 2" in html


    def test_http_requires_session_origin_and_matching_csrf(self):
        store = self.store
        user = SimpleNamespace(profile=AccountProfile("owner"))
        auth = SimpleNamespace(origin="https://example.com", cookie_name="session")
        env = {"HTTP_ORIGIN": auth.origin, "HTTP_COOKIE": "session=" + "s" * 43}
        token = _token(env, auth, PATH)

        def post(csrf, origin=auth.origin, identity=user):
            body = urlencode({key: values[0] for key, values in form(csrf=csrf).items()}).encode()
            req = env | {"HTTP_ORIGIN": origin, "CONTENT_TYPE": "application/x-www-form-urlencoded",
                         "CONTENT_LENGTH": str(len(body)), "wsgi.input": BytesIO(body)}
            return serve(store, auth, identity, req, "POST")

        assert serve(store, auth, None, env, "GET")[0] == "303 See Other"
        assert post(token, identity=None)[0] == "401 Unauthorized"
        assert post(token, origin="https://wrong.example")[0] == "403 Forbidden"
        assert post(_token(env, auth, "/start/week"))[0] == "403 Forbidden"
        assert post(token)[0] == "303 See Other"
        assert serve(store, auth, user, env, "GET")[0] == "200 OK"
        assert read_summary(store, user.profile)["total"] == 1
