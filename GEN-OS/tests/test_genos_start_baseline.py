import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlencode

from genos_workspace import i18n, start_baseline as baseline
from genos_workspace.progress import AccountProfile, ProgressStore


class BaselineTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProgressStore(Path(tmp.name) / "progress.sqlite3")
        self.owner = AccountProfile("owner")
        self.other = AccountProfile("other")
        self.day = baseline._today().isoformat()

    def form(self, group, **values):
        return parse_qs(urlencode({
            "action": "save", "group": group, "measured_on": self.day, **values,
        }), keep_blank_values=True)

    def test_optional_body_and_zero_life_records_do_not_record_progress(self):
        baseline.submit(self.store, self.owner, self.form("life", satisfaction="0"))
        baseline.submit(self.store, self.owner, self.form("body", weight="64,25", movement="0"))
        view = baseline.render(self.store, self.owner)
        self.assertIn("<dd>0</dd>", view)
        self.assertIn("<dd>64.25</dd>", view)
        self.assertIn(f'<time datetime="{self.day}">{self.day}</time>', view)
        self.assertEqual(self.store.attempts(self.owner), ())
        self.assertEqual(self.store.history(self.owner), ())

    def test_body_range_and_duration_effort_are_coupled(self):
        for values in (
            {}, {"weight": "70kg"}, {"weight": "700.01"}, {"weight": "1e2"},
            {"weight": "NaN"}, {"movement": "-1"}, {"movement": "10081"},
            {"sleep_minutes": "1441"}, {"energy": "11"}, {"energy": "3.5"},
            {"effort": "2"}, {"route_minutes": "22"}, {"effort": "11", "route_minutes": "35"},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                baseline.submit(self.store, self.owner, self.form("body", **values))
        baseline.submit(self.store, self.owner, self.form("body", effort="0", route_minutes="40"))
        self.assertIn("<dd>40</dd>", baseline.render(self.store, self.owner))

    def test_validation_of_dates_and_external_results(self):
        for values in (
            {"satisfaction": "9.5"}, {"satisfaction": "11"}, {"satisfaction": "9", "measured_on": "2001-02-29"},
            {"satisfaction": "9", "measured_on": "30.11.2026"},
            {"satisfaction": "9", "measured_on": "9999-01-01"},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                baseline.submit(self.store, self.owner, self.form("life", **values))
        for group, values in (
            ("swls", {"swls_score": "36", "test_language": "en"}),
            ("swls", {"swls_score": "34"}),
            ("iq", {"iq_score": "110", "test_language": "uk"}),
            ("iq", {"iq_score": "999", "test_name": "Example A", "test_language": "uk"}),
            ("iq", {"iq_score": "110", "test_name": "test", "test_language": "a\x00b"}),
        ):
            with self.subTest(group=group, values=values), self.assertRaises(ValueError):
                baseline.submit(self.store, self.owner, self.form(group, **values))
        form = self.form("life", satisfaction="2")
        form["satisfaction"].append("6")
        with self.assertRaises(ValueError):
            baseline.submit(self.store, self.owner, form)
        self.assertIn("Записей пока нет.", baseline.render(self.store, self.owner))

    def test_profile_isolation_and_owner_deletion(self):
        form = self.form("iq", iq_score="110", test_name="<Example A>", test_language='"><script>')
        form["profile"] = [self.other.key]  # Never an authority.
        baseline.submit(self.store, self.owner, form)
        with closing(sqlite3.connect(self.store.path)) as db:
            entry = str(db.execute("SELECT id FROM start_baseline_entry").fetchone()[0])
        delete = {"action": ["delete"], "entry": [entry]}
        baseline.submit(self.store, self.other, delete)
        view = baseline.render(self.store, self.owner, csrf='"><script>')
        self.assertIn("&lt;Example A&gt;", view)
        self.assertNotIn("<script>", view)
        self.assertNotIn("Example A", baseline.render(self.store, self.other))
        baseline.submit(self.store, self.owner, delete)
        self.assertIn("Записей пока нет.", baseline.render(self.store, self.owner))

    def test_no_guest_access_to_read_or_write(self):
        with self.assertRaises(ValueError):
            baseline.render(self.store, None)
        with self.assertRaises(ValueError):
            baseline.submit(self.store, "anonymous session", self.form("life", satisfaction="2"))

    def test_comparison_uses_distinct_dates_and_same_measure_only(self):
        for day, values in (
            ("2000-01-01", {"weight": "64.25", "movement": "7"}),
            ("2000-01-02", {"weight": "64.5", "effort": "1", "route_minutes": "3"}),
            ("2000-01-02", {"weight": "65.75"}),
        ):
            baseline.submit(self.store, self.owner, self.form("body", measured_on=day, **values))
        view = baseline.render(self.store, self.owner)
        comparison = view.split("Два последних наблюдения")[1].split("</section>")[0]
        self.assertIn("64.25", comparison)
        self.assertIn("65.75", comparison)
        self.assertNotIn("64.5", comparison)
        self.assertNotIn("Обычная активность", comparison)
        self.assertNotIn("Как ощущалось", comparison)

    def test_timeline_keeps_latest_value_per_date_and_metric_and_preserves_gaps(self):
        def save(owner, group, day, **values):
            baseline.submit(self.store, owner, self.form(group, measured_on=day, **values))
        save(self.owner, "body", "2025-02-01", sleep_minutes="350", energy="3")
        save(self.owner, "body", "2025-02-01", sleep_minutes="390")
        save(self.owner, "life", "2025-02-01", satisfaction="2")
        save(self.owner, "body", "2025-02-02", movement="0", energy="0")
        save(self.other, "body", "2025-02-03", sleep_minutes="888")
        view = baseline.render(self.store, self.owner).split('<table>', 1)[1].split('</table>', 1)[0]
        self.assertIn("<td>390</td><td>3</td>", view)
        self.assertIn('</span></td><td>2</td>', view)
        self.assertIn("<td>0</td><td>0</td>", view)
        self.assertIn('aria-label="Нет записи"', view)
        self.assertLess(view.index("2025-02-02"), view.index("2025-02-01"))
        for absent in ("350", "888", "2025-02-03"):
            self.assertNotIn(absent, view)
        self.assertEqual(self.store.history(self.owner), ())

    def test_history_paginates_with_all_entries_reachable(self):
        for _ in range(21):
            baseline.submit(self.store, self.owner, self.form("life", satisfaction="5"))
        first = baseline.render(self.store, self.owner)
        self.assertEqual(first.count('name="entry"'), 20)
        self.assertIn("page=2", first)
        second = baseline.render(self.store, self.owner, query="page=2")
        self.assertEqual(second.count('name="entry"'), 1)
        self.assertIn('name="entry" value="1"', second)
        self.assertEqual(second, baseline.render(self.store, self.owner, query="page=123456789"))

    def test_localized_navigation_and_attribution(self):
        for lang, expected in (("en", "My metrics"), ("uk", "Мої метрики")):
            token = i18n._LOCALE.set(lang)
            try:
                view = baseline.render(self.store, self.owner)
                self.assertIn(expected, view)
                self.assertIn("mynextmove.org/explore/ip", view)
                self.assertIn("eddiener.com/satisfaction-with-life-scale-swls", view)
                self.assertIn("oecd.org/en/publications/", view)
            finally:
                i18n._LOCALE.reset(token)
