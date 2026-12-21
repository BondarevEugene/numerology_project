import unittest
from datetime import date
from tempfile import TemporaryDirectory
from unittest.mock import patch

from genos_workspace import start_week as week
from genos_workspace.i18n import _LOCALE
from genos_workspace.progress import AccountProfile, ProgressStore


class WeekTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = ProgressStore(folder.name + "/progress.sqlite")
        self.alice = AccountProfile("alice")
        self.bob = AccountProfile("bob")
        self.day = patch.object(week, "_today", return_value=date(2026, 12, 21))
        self.clock = self.day.start()
        self.addCleanup(self.day.stop)

    def start(self, owner=None, selector=None, **fields):
        form = {
            "action": ["start"], "priority": ["mind"], "minutes": ["5"], "zone": ["UTC"],
            "vectors": ["mind", "body", "soul"],
        }
        form.update(fields)
        return week.submit(self.store, owner or self.alice, form, selector=selector)

    def act(self, action, owner=None, day="2026-12-21", vector="mind"):
        return week.submit(self.store, owner or self.alice,
                           {"action": [action], "date": [day], "vector": [vector]})

    def html(self, owner=None):
        return week.render(self.store, owner or self.alice, csrf='"&')

    def counts(self, owner=None):
        with week._db(self.store) as db:
            row = week._week(db, owner or self.alice)
            if row is None:
                return None
            return dict(db.execute("SELECT state,COUNT(*) FROM genos_week_task WHERE week=? GROUP BY state",
                                   (row["id"],)))

    def test_plan_keeps_exactly_one_per_enabled_vector_and_does_not_reset(self):
        self.start(vectors=["mind", "soul"])
        self.assertEqual({"open": 14}, self.counts())
        self.act("complete")
        self.start()
        self.assertEqual({"done": 1, "open": 13}, self.counts())
        self.assertIn("<strong>1 XP</strong>", self.html())
        self.assertIn('name="csrf" value="&quot;&amp;"', self.html())
        self.assertNotIn('class="start-week-task start-week-body"', self.html())

    def test_idempotence_pause_skip_swap_undo_and_isolation(self):
        self.start()
        self.act("pause")
        self.act("complete")
        self.assertEqual({"open": 21}, self.counts())
        self.act("resume")
        self.act("complete", day="2026-12-22")
        self.act("skip", vector="body")
        self.act("complete", vector="body")  # requires undo first
        self.act("swap", vector="soul")
        self.act("swap", vector="soul")
        self.act("complete")
        self.act("complete")
        self.assertEqual({"done": 1, "open": 19, "skipped": 1}, self.counts())
        self.act("undo")
        self.act("undo")
        self.assertEqual({"open": 20, "skipped": 1}, self.counts())
        self.assertNotIn("<strong>1 XP</strong>", self.html())
        self.assertIsNone(self.counts(self.bob))
        self.start(self.bob)
        self.assertEqual({"open": 21}, self.counts(self.bob))
        with week._db(self.store) as db:
            row = week._week(db, self.alice)
            self.assertEqual(1, db.execute("SELECT SUM(swapped) FROM genos_week_task WHERE week=?",
                                           (row["id"],)).fetchone()[0])

    def test_expired_plan_cannot_be_edited_but_xp_is_kept(self):
        self.start()
        self.act("complete")
        self.clock.return_value = date(2026, 12, 28)
        self.act("undo")
        self.assertIn("<strong>1 XP</strong>", self.html())
        self.assertIn("Неделя завершилась", self.html())
        self.assertIn("Выполненное за прошлые недели", self.html())
        self.start(vectors=["mind"])
        self.assertEqual({"open": 7}, self.counts())
        self.assertIn("<strong>1 XP</strong>", self.html())
        self.assertIn("Выполненное за прошлые недели", self.html())
        self.assertIn('datetime="2026-12-21"', self.html())
        self.assertNotIn("Выполненное за прошлые недели", self.html(self.bob))

    def test_model_requires_explicit_opt_in_and_sees_no_user_data(self):
        calls = []

        def selector(context):
            calls.append(context)
            return [{"mind": f"mind-{i}", "body": f"body-{i}", "soul": f"soul-{i}"} for i in range(1, 8)]

        self.start(selector=selector)
        self.assertFalse(calls)
        self.start(self.bob, selector=selector, ai=["yes"], user_text=["secret"])
        self.assertEqual(1, len(calls))
        self.assertEqual({"catalog", "priority", "minutes", "language"}, set(calls[0]))
        self.assertNotIn("secret", repr(calls))
        self.assertNotIn("bob", repr(calls))
        self.assertTrue(all(entry["minutes"] == 5 for entry in calls[0]["catalog"]))
        self.assertIn("подобраны ИИ", self.html(self.bob))

    def test_fallback_on_malformed_or_unavailable_model(self):
        def broken(_):
            raise TimeoutError

        for i, selector in enumerate((broken, lambda _: [{}] * 7, lambda _: [{"mind": "mind-1"}] * 7,
                                      lambda _: [{"mind": "unreviewed"}] * 7)):
            owner = AccountProfile(f"broken-{i}")
            self.start(owner, selector=selector, ai=["yes"], vectors=["mind"])
            self.assertEqual({"open": 7}, self.counts(owner))
            self.assertIn("Используем готовую подборку", self.html(owner))

    def test_larger_budget_adds_reflection_without_increasing_exertion(self):
        self.start(minutes=["15"])
        self.assertIn("Дольше двигаться не нужно.", self.html())
        self.assertIn("маленький шаг на завтра", self.html())

    def test_validation_and_language(self):
        with self.assertRaises(ValueError):
            self.start(zone=["../private"])
        with self.assertRaises(ValueError):
            self.start(vectors=["body"])
        with self.assertRaises(PermissionError):
            week.submit(self.store, "unsafe", {})
        for lang, title in (("uk", "Мій тиждень розвитку"), ("en", "My growth week")):
            token = _LOCALE.set(lang)
            try:
                self.assertIn(title, self.html())
            finally:
                _LOCALE.reset(token)
