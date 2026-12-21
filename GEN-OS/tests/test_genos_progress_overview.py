import sqlite3
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from genos_workspace import i18n, learning_chapter, progress_overview, route, start_baseline, start_week
from genos_workspace.progress import AccountProfile, ProgressStore


class ProgressOverviewTest(unittest.TestCase):
    DAY = date(2026, 12, 21)

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = ProgressStore(Path(temp.name) / "progress.sqlite3")
        self.owner = AccountProfile("owner")
        self.other = AccountProfile("other")

    def plan(self):
        start_week.submit(self.store, self.owner, {
            "action": ["start"], "zone": ["UTC"], "vectors": ["body", "mind"],
            "minutes": ["5"], "priority": ["body"],
        })

    def test_private_empty_overview_and_untracked_learning(self):
        with self.assertRaises(PermissionError):
            progress_overview.render(self.store, "guest")
        empty = progress_overview.render(self.store, self.owner)
        self.assertIn("Неделя ещё не собрана", empty)
        self.assertIn("не отслеживает прохождение внешних курсов", empty)
        self.assertIn('href="/history"', empty)
        self.assertIn('href="/progress/courses"', empty)
        model = progress_overview.read(self.store, self.owner)
        self.assertIsNone(model.week)
        self.assertIsNone(model.baseline_date)
        self.assertEqual({row.state for row in model.chapters}, {"open", "locked"})
        with closing(sqlite3.connect(self.store.path)) as db:
            self.assertFalse(db.execute("SELECT name FROM sqlite_master WHERE name='genos_week'").fetchone())

    def test_plan_counts_recent_and_next_are_from_week_records(self):
        with patch.object(start_week, "_today", return_value=self.DAY):
            self.plan()
            for vector, action in (("mind", "complete"), ("body", "skip")):
                start_week.submit(self.store, self.owner, {
                    "action": [action], "date": [self.DAY.isoformat()], "vector": [vector],
                })
        with patch.object(start_week, "_today", return_value=date(2026, 12, 23)):
            model = progress_overview.read(self.store, self.owner)
            self.assertEqual(model.week.counts, {
                "total": 14, "done": 1, "planned": 10, "skipped": 1, "unmarked": 2,
            })
            self.assertTrue(model.week.today_open)
            self.assertEqual(model.tracks, (("mind", [1, 7], 1), ("body", [0, 7], 0), ("soul", None, 0)))
            self.assertEqual({(row[1], row[2]) for row in model.recent}, {("mind", "done"), ("body", "skipped")})
            rendered = progress_overview.render(self.store, self.owner)
            self.assertIn("Открыть задачу на сегодня", rendered)
            self.assertIn("Последние отметки практики", rendered)
            other = progress_overview.read(self.store, self.other)
            self.assertIsNone(other.week)
            self.assertEqual(other.recent, ())
        with patch.object(start_week, "_today", return_value=date(2026, 12, 29)):
            model = progress_overview.read(self.store, self.owner)
            self.assertEqual(model.week.state, "closed")
            self.assertEqual(model.week.counts["planned"], 0)

    def test_chapters_respect_rules_and_do_not_leak_answers(self):
        prefix = learning_chapter.prefix("facilitation")
        self.store.save(self.owner, route.ROLE, ("private skill",))
        self.store.save_attempt(self.owner, route.FIRST, ("NEVER_RENDER_THIS",))
        self.store.save_attempt(self.owner, prefix + "step-0", ("NEVER_RENDER_THIS",))
        self.store.save_attempt(self.owner, learning_chapter.prefix("retro-experiment") + "step-0", ("private",))
        with closing(sqlite3.connect(self.store.path)) as db, db:
            # A malformed payload cannot affect this metadata-only dashboard.
            db.execute("UPDATE practice_attempt SET answers='not JSON' WHERE profile=?", (self.owner.key,))
        state = progress_overview.read(self.store, self.owner)
        by_id = {row.slug: row for row in state.chapters}
        self.assertEqual(by_id["facilitation"].state, "wip")
        self.assertEqual(by_id["retro-experiment"].state, "locked")
        self.assertEqual(by_id["retro-experiment"].steps, 0)
        self.assertEqual(len(state.route.evidence), 1)
        model_html = progress_overview.render(self.store, self.owner)
        self.assertIn("Продолжить начатую главу", model_html)
        self.assertNotIn("NEVER_RENDER_THIS", model_html)
        self.assertNotIn("private skill", model_html)
        self.assertEqual(len(progress_overview.read(self.store, self.other).route.evidence), 0)

    def test_baseline_only_exposes_latest_date_and_compact_links(self):
        values = {"action": ["save"], "group": ["iq"], "measured_on": ["2020-01-01"],
                  "test_name": ["PRIVATE RESULT NAME"], "test_language": ["uk"], "iq_score": ["147"]}
        start_baseline.submit(self.store, self.owner, values)
        baseline = progress_overview.read(self.store, self.owner)
        self.assertEqual(baseline.baseline_date, "2020-01-01")
        self.assertIsNone(progress_overview.read(self.store, self.other).baseline_date)
        model_html = progress_overview.render(self.store, self.owner)
        self.assertNotIn("PRIVATE RESULT NAME", model_html)
        self.assertNotIn("147", model_html)
        self.assertIn("2020-01-01", model_html)
        compact = progress_overview.render(self.store, self.owner, compact=True)
        self.assertIn('href="/progress"', compact)
        self.assertIn('href="/history"', compact)
        self.assertNotIn("2020-01-01", compact)
        self.assertNotIn("Курсы и материалы", compact)

    def test_manual_course_stats_are_labeled_as_unverified(self):
        data = {"total": 3, "not_started": 1, "in_progress": 1, "completed": 1}
        populated = progress_overview.render(self.store, self.owner, course_summary=data)
        self.assertIn("Эти отметки не подтверждены учебной платформой", populated)
        self.assertIn("Отмечено завершённым</dt><dd>1", populated)
        empty = progress_overview.render(self.store, self.owner, course_summary=dict.fromkeys(data, 0))
        self.assertIn("В личном трекере ещё нет записей.", empty)
        self.assertNotIn("Отмечено завершённым", empty)

    def test_ukrainian_and_english(self):
        for lang, title in (("en", "My progress"), ("uk", "Мій прогрес")):
            token = i18n._LOCALE.set(lang)
            try:
                self.assertIn(title, progress_overview.render(self.store, self.owner, compact=True))
            finally:
                i18n._LOCALE.reset(token)
