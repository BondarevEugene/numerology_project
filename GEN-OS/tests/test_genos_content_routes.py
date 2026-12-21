"""Cabinet menu coverage and links for all three development tracks."""
import unittest
from urllib.parse import urlsplit

from genos_workspace import cabinet, section_guide
from genos_workspace.__main__ import create_app
from genos_workspace.catalog import Profession, Skill
from test_genos_cabinet_progress_integration import PersonalProgressIntegrationTest as Fixture
from test_genos_learning_chapter import LearningChapterTest


class SectionCoverageTest(unittest.TestCase):
    setUp = LearningChapterTest.setUp
    request = LearningChapterTest.request
    closed = Fixture.closed
    login = Fixture.login

    def test_signed_in_sections_and_first_use_destinations(self):
        self.closed()
        self.app = create_app({
            "13-2011.00": Profession("13-2011.00", "Accountant", "Work with accounts", (Skill("onet:skill:2.A.2.a", "Critical Thinking", "essential"),)),
        }, self.store, account_origin="http://localhost", closed=True)
        self.login("first")
        paths = {path for path, _, _ in cabinet.SECTIONS}
        self.assertEqual(paths, set(section_guide.GUIDES))
        for path in sorted(paths):
            with self.subTest(path=path):
                status, _, markup = self.request(path)
                self.assertEqual(status, "200 OK")
                self.assertIn('class="cab-section-guide"', markup)
                destination = section_guide.GUIDES[path][1]
                self.assertIn(f'href="{destination}"', markup)
                uri = urlsplit(destination)
                target, _, html = self.request((uri.path or path) + ("?" + uri.query if uri.query else ""))
                self.assertEqual(target, "200 OK")
                if uri.fragment:
                    self.assertIn(f'id="{uri.fragment}"', html)

    def test_each_track_can_prepare_its_own_week(self):
        self.closed()
        self.login("first")
        for focus, topic in (("mind", "mind"), ("body", "body"), ("soul", "people")):
            with self.subTest(focus=focus):
                _, _, start = self.request("/start")
                self.assertIn(f'/learning?topic={topic}', start)
                self.assertIn("/start/body" if focus == "body" else f"/start/week?focus={focus}", start)
                status, _, setup = self.request(f"/start/week?focus={focus}")
                self.assertEqual(status, "200 OK")
                self.assertIn(f'<option value="{focus}" selected>', setup)
                self.assertIn(f'name="vectors" value="{focus}" checked', setup)
                self.assertEqual(setup.count(' checked'), 1)
        progress = self.request("/progress")[2]
        self.assertIn("Практика по направлениям", progress)
        self.assertEqual(progress.count("Нет в плане"), 3)
