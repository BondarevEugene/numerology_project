import re
import sqlite3
import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from numerology_suite import create_app  # establishes shared module roots

# isort: split
from daily_focus import weekly_summary
from werkzeug.datastructures import MultiDict
from werkzeug.test import Client
from werkzeug.wrappers import Response

PATH = "/cabinet/focus"
DAY = date(2026, 12, 26)


class DailyFocusTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = str(Path(self.folder.name) / "portal.sqlite")
        self.app = create_app({
            "TESTING": True, "DATABASE": self.database,
            "SECRET_KEY": "test-secret-" + "x" * 32,
            "PILOT_CODE": "test-only-invite",
            "SESSION_COOKIE_SECURE": False,
        })
        self.client = Client(self.app, Response)
        self.other = Client(self.app, Response)
        assert self.client.get(PATH).status_code == 302
        self.csrf = self.log_in(self.client, "focus-owner")
        self.csrf_other = self.log_in(self.other, "focus-other")
        self.clock = patch("daily_focus.today", return_value=DAY)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    @staticmethod
    def log_in(client, username):
        page = client.get("/register")
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        assert client.post("/register", data={
            "csrf": csrf, "login": username,
            "password": "test-only-password-123", "invite": "test-only-invite",
        }).status_code == 303
        page = client.get(PATH)
        assert page.status_code == 200
        return re.search(r'name="csrf" value="([^"]+)"', page.text)[1]

    def rows(self, sql, *args):
        with sqlite3.connect(self.database) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql, args)]

    def owner(self, login="focus-owner"):
        return self.rows("SELECT id FROM account WHERE login=?", login)[0]["id"]

    def post(self, action, **fields):
        return self.client.post(PATH, data={"csrf": self.csrf, "action": action, **fields})

    def create(self, domain="work", symbol=""):
        response = self.post("create", basis=domain, symbol=symbol, consent="1")
        assert response.status_code == 303
        return self.rows("SELECT * FROM daily_focus_entry WHERE user_id=? ORDER BY id DESC",
                         self.owner())[0]

    def test_daily_choice_and_week_are_based_only_on_real_records(self):
        response = self.client.get(PATH)
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Robots-Tag"] == "noindex, nofollow"
        assert "Фокус дня" in response.text
        assert 'data-count="saved">0' in response.text
        assert not self.rows("SELECT * FROM daily_focus_entry")
        assert self.post("create", basis="lab", consent="1").status_code == 400
        assert self.post("create", basis="work").status_code == 400
        assert self.post("create", basis="wrong", consent="1").status_code == 400
        assert self.post("create", basis="work", symbol="11", consent="1").status_code == 400
        assert self.client.post(PATH, data={"csrf": "wrong", "action": "create",
                                            "basis": "work", "consent": "1"}).status_code == 400
        assert self.client.post(PATH, data=MultiDict([
            ("csrf", self.csrf), ("action", "create"), ("basis", "work"),
            ("basis", "rest"), ("consent", "1"),
        ])).status_code == 400
        entry = self.create("work", "8")
        assert entry["basis"] == "manual" and entry["domain"] == "work"
        assert entry["symbol"] == 8 and entry["rating_value"] is None
        assert self.post("create", basis="rest", consent="1").status_code == 400
        page = self.client.get(PATH).text
        assert entry["question"] in page and entry["step"] in page
        assert "Не прогноз" in page
        assert 'data-count="saved">1' in page
        assert 'data-count="tried">0' in page
        assert 'data-count="planned">1' in page
        assert 'data-count="saved">0' in self.other.get(PATH).text
        assert entry["question"] not in self.other.get(PATH).text

    def test_lab_choice_uses_latest_actual_self_rating_and_separate_symbol(self):
        uid = self.owner()
        other_uid = self.owner("focus-other")
        prior = (DAY - timedelta(days=2)).isoformat()
        latest = (DAY - timedelta(days=1)).isoformat()
        with sqlite3.connect(self.database) as db:
            # Older zero and another account zero must not drive this choice.
            db.executemany(
                "INSERT INTO personality_checkin(user_id,day,domain,value,updated) VALUES(?,?,?,?,?)",
                [(uid, prior, "meaning", 0, prior),
                 (uid, latest, "work", 4, latest),
                 (uid, latest, "rest", 0, latest),
                 (other_uid, DAY.isoformat(), "learning", 0, DAY.isoformat())],
            )
        with patch("urllib.request.urlopen", side_effect=AssertionError("no network allowed")) as urlopen:
            entry = self.create("lab", "3")
            assert not urlopen.called
        assert entry["basis"] == "lab"
        assert entry["domain"] == "rest"
        assert entry["rating_day"] == latest and entry["rating_value"] == 0
        assert entry["symbol"] == 3
        page = self.client.get(PATH).text
        assert "0/10" in page and latest in page
        assert "Она не определяла вопрос или действие" in page
        # A symbol-only edit leaves the practical recommendation unchanged.
        assert self.post("edit", entry=entry["id"], question=entry["question"],
                         step=entry["step"], symbol="9", confirm="1").status_code == 303
        updated = self.rows("SELECT * FROM daily_focus_entry WHERE id=?", entry["id"])[0]
        assert updated["question"] == entry["question"] and updated["step"] == entry["step"]
        assert updated["symbol"] == 9

    def test_feedback_edit_delete_and_owner_isolation(self):
        entry = self.create("relationships")
        eid = entry["id"]
        for action, data in (
            ("feedback", {"status": "tried", "useful": "1"}),
            ("edit", {"question": "x", "step": "y", "confirm": "1"}),
            ("delete", {"confirm": "1"}),
        ):
            assert self.other.post(PATH, data={
                "csrf": self.csrf_other, "action": action, "entry": eid, **data,
            }).status_code == 404
        assert self.post("feedback", entry=eid, status="skipped", useful="1").status_code == 400
        assert self.post("feedback", entry=eid, status="tried", useful="2").status_code == 400
        assert self.post("feedback", entry=eid, status="tried", useful="0").status_code == 303
        page = self.client.get(PATH).text
        assert 'data-count="tried">1' in page and "не помогло" in page
        assert self.post("edit", entry=eid, question="x" * 181, step="y",
                         confirm="1").status_code == 400
        assert self.post("edit", entry=eid, question=entry["question"], step=entry["step"],
                         symbol="4", confirm="1").status_code == 303
        updated = self.rows("SELECT * FROM daily_focus_entry WHERE id=?", eid)[0]
        assert updated["status"] == "tried" and updated["useful"] == 0

        assert self.post("edit", entry=eid, question="<script>alert(1)</script>",
                         step="My own little step", confirm="1").status_code == 303
        updated = self.rows("SELECT * FROM daily_focus_entry WHERE id=?", eid)[0]
        assert updated["status"] == "planned" and updated["useful"] is None
        page = self.client.get(PATH).text
        assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
        assert "<script>alert(1)</script>" not in page
        assert self.post("feedback", entry=eid, status="skipped").status_code == 303
        assert 'data-count="skipped">1' in self.client.get(PATH).text
        assert self.post("delete", entry=eid).status_code == 400
        assert self.post("delete", entry=eid, confirm="1").status_code == 303
        assert not self.rows("SELECT * FROM daily_focus_entry")
        assert 'data-count="saved">0' in self.client.get(PATH).text

    def test_prior_days_can_be_reviewed_and_counts_do_not_score_personality(self):
        with patch("daily_focus.today", return_value=DAY - timedelta(days=8)):
            old = self.create("clarity")
            assert self.post("feedback", entry=old["id"], status="tried", useful="1").status_code == 303
        with patch("daily_focus.today", return_value=DAY - timedelta(days=1)):
            past = self.create("learning")
            assert self.post("feedback", entry=past["id"], status="tried").status_code == 303
        self.create("rest")
        page = self.client.get(PATH).text
        assert 'data-count="saved">2' in page
        assert 'data-count="tried">1' in page
        assert "В предыдущие 7 дней: сохранено 1, попробовано 1" in page
        assert past["question"] in page
        assert self.post("feedback", entry=past["id"], status="tried", useful="1").status_code == 303
        data = self.rows("SELECT * FROM daily_focus_entry WHERE user_id=?", self.owner())
        current, previous = weekly_summary(data, DAY)
        assert current["saved"] == 2 and current["useful"] == 1
        assert previous["saved"] == 1 and previous["useful"] == 1
        assert sum(item["status"] == "empty" for item in current["days"]) == 5
