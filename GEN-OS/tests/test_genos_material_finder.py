import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import test_genos_learning_chapter as chapter_test
from genos_workspace import accounts, material_finder as finder
from genos_workspace.__main__ import create_app
from genos_workspace.catalog import Profession, Skill


class MaterialFinderTest(unittest.TestCase):
    setUp = chapter_test.LearningChapterTest.setUp
    request = chapter_test.LearningChapterTest.request

    def test_reviewed_and_contextual_reasons_are_different(self):
        page = self.request(finder.url(lab="neuro-trace"))[2]
        self.assertEqual(page.count('class="find-result"'), 3)
        self.assertIn("Подобрано редактором", page)
        self.assertIn("Конкретный раздел", page)
        self.assertNotIn("В запросе опознаны", page)
        page = self.request(finder.url(q="Action potential phases on a graph") + "&lang=en")[2]
        self.assertIn("Matches the task and subject", page)
        self.assertIn("Recognized in your query", page)
        self.assertIn('data-resource="openstax-action-potential"', page)
        self.assertLessEqual(page.count('class="find-result"'), 3)

    def test_miss_is_not_an_external_request_and_returns_an_editable_query(self):
        page = self.request(finder.url(q="Align suspension axles", context="Automotive mechanics"))[2]
        self.assertIn("Подходящего материала пока нет", page)
        self.assertIn('readonly rows="2">Align suspension axles Automotive mechanics', page)
        self.assertNotIn('rel="noopener noreferrer"', page)
        negated = finder.default_index().search("Action potential graph not required", "Neuroscience")
        self.assertEqual(negated, ())
        self.assertEqual(finder.default_index().search("research", "Action potential graph"), ())

    def test_canonical_skill_scope_comes_from_the_catalogue(self):
        skill = Skill("onet:skill:example", "Action potential graph", "skill")
        profession = Profession("example", "Research technicians", "A test role", (skill,))
        self.app = create_app({profession.key: profession}, self.store)
        href = finder.url(role=profession.key, skill=skill.key)
        status, _, page = self.request(href + "&lang=uk")
        self.assertEqual(status, "200 OK")
        self.assertIn("Довідник професій", page)
        self.assertIn("Research technicians", page)
        self.assertIn("Потенціал дії: фази на графіку", page)
        self.assertIn("skill=onet%3Askill%3Aexample&amp;lang=en", page)
        self.assertEqual(self.request(finder.url(role=profession.key, skill="foreign"))[0], "404 Not Found")
        self.assertEqual(self.request("/learning/find?role=example&q=one&q=two")[0], "400 Bad Request")
        self.assertEqual(self.request("/learning/find?q=%0afooter")[0], "400 Bad Request")
        page = self.request(finder.url(q='<script>alert("x")</script>'))[2]
        self.assertNotIn('<script>alert("x")</script>', page)
        self.assertIn("&lt;script&gt;", page)

    def test_closed_pilot_does_not_expose_search_to_guests(self):
        auth = accounts.Accounts(self.store, "http://localhost")
        key = auth.issue("reviewer")
        self.app = create_app({}, self.store, account_origin=auth.origin, closed=True)
        self.assertEqual(self.request(finder.PATH)[0], "303 See Other")
        _, headers, _ = self.request("/account", {"login": "reviewer", "key": key})
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]
        self.assertEqual(self.request(finder.PATH)[0], "200 OK")
        status, _, page = self.request(finder.url(q="Як підготувати PDF для друку?") + "&lang=uk")
        self.assertEqual(status, "200 OK")
        self.assertIn("Розпізнано за змістом завдання", page)
        self.assertIn("<strong>підготувати</strong><strong>pdf для друку</strong>", page)
        self.assertIn('data-resource="adobe-preflight"', page)
        _, _, page = self.request(finder.url(q="Перевірити PDF для друку на віруси") + "&lang=uk")
        self.assertNotIn('class="find-result"', page)

    def test_reviewed_export_loads_no_content_and_rejects_duplicates(self):
        row = {
            "key": "approved-laser-metadata",
            "resource": {"provider": "Example Technical Library", "kind": "lesson",
                         "title": "Laser alignment basics", "links": {"en": "https://example.com/laser"}},
            "skill": "Laser alignment", "apply": "Read the introduction before the example.",
            "depth": "section", "tags": ["Industrial laser alignment"],
            "match": {"actions":["align*"],"targets":["laser"],"exclude":[],"context":[]},
        }
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "reviewed.json"
            path.write_text(json.dumps({"version": 2, "entries": [row]}))
            entries = finder.load_export(path)
            self.app = create_app({}, self.store, material_export=entries)
            page = self.request(finder.url(q="laser alignment"))[2]
            self.assertIn('href="https://example.com/laser"', page)
            self.assertIn("Конкретный раздел", page)
            with self.assertRaises(ValueError):
                finder.default_index(entries * 2)
            row["concepts"] = {"actions": ["count-frequency"], "targets": []}
            row["match"]["targets"] = ["inventory code"]
            path.write_text(json.dumps({"version": 3, "entries": [row]}))
            entries = finder.load_export(path)
            found = finder.default_index(entries).search("How many times does that inventory code occur?")
            self.assertEqual([result.entry.key for result in found], ["approved-laser-metadata"])
            self.assertTrue(found[0].paraphrase)
            row["concepts"]["actions"] = ["missing-concept"]
            path.write_text(json.dumps({"version": 3, "entries": [row]}))
            with self.assertRaises(ValueError):
                finder.load_export(path)
            del row["concepts"]
            row["resource"]["links"]["en"] = "javascript:alert(1)"
            path.write_text(json.dumps({"version": 2, "entries": [row]}))
            with self.assertRaises(ValueError):
                finder.load_export(path)
