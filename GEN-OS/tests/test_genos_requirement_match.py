from collections import defaultdict
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from genos_workspace.requirement_match import APP_ID, Matcher, aliases, build, read_requirements

HERE = Path(__file__).resolve().parents[1]
A = "onet:13-2011.00"
W = "onet:53-7065.00"
D = "onet:27-1024.00"
IT = "onet:15-1252.00"
EXACT = "esco:exact"
BROAD = "esco:broad"
CRIT = "onet:skill:2.A.2.a"
MON = "onet:skill:2.A.2.d"


def taxo():
    skills = defaultdict(dict, {
        A: {CRIT: ("Critical Thinking", "", "skill")},
        W: {MON: ("Monitoring", "", "skill"), CRIT: ("Critical Thinking", "", "skill")},
        D: {"onet:tool:adobe photoshop": ("Adobe Photoshop", "", "tool")},
        IT: {"onet:tool:python": ("Python", "", "tool")},
        EXACT: {"esco:skill:one": ("Test computer software", "тестувати програмне забезпечення", "essential")},
        BROAD: {"esco:skill:two": ("Develop civil engineering plans", "", "essential")},
    })
    return SimpleNamespace(roles=dict.fromkeys(skills), skills=skills,
                           links=defaultdict(set, {IT: {(EXACT, "exactMatch"), (BROAD, "closeMatch")}}),
                           editions={"onet":"30.3", "esco":"1.2.1"})


class RequirementMatcherTest(unittest.TestCase):
    def setUp(self):
        self.ref = taxo()
        self.matcher = Matcher(self.ref, aliases(HERE / "genos_workspace/requirement_aliases.json"))

    def test_same_term_in_different_application_areas(self):
        text = "Перевірка розбіжностей"
        self.assertEqual(self.matcher.match(A, "", text), ("unmapped", ()))
        for role, area, expected in ((A,"accounting-reconciliation",CRIT), (W,"warehouse-control",MON)):
            status, options = self.matcher.match(role, area, text)
            self.assertEqual(status, "needs_review")
            self.assertEqual([(term.skill, match) for term, match in options], [(expected, "editorial_alias")])
        self.assertEqual(self.matcher.match(A, "warehouse-control", text), ("unmapped", ()))

    def test_lexical_not_demand_and_no_crosswalk_by_close_match(self):
        self.assertEqual(self.matcher.match("", "", "Python"), ("unknown_role", ()))
        self.assertEqual(self.matcher.match(IT,"","Python не требуется")[0], "review_negation")
        self.assertEqual(self.matcher.match(D,"","Python")[0], "unmapped")
        option = self.matcher.match(IT,"","Test computer software")[1][0][0]
        self.assertEqual((option.skill, option.scope), ("esco:skill:one", "exact_occupation_crosswalk"))
        self.assertEqual(self.matcher.match(IT,"","Develop civil engineering plans")[0],"unmapped")
        self.assertEqual(self.matcher.match(IT,"","test; computer; software")[0],"unmapped")
        self.assertEqual(self.matcher.match(IT,"","тестувати програмне забезпечення")[1][0][0].skill,"esco:skill:one")

    def test_bounded_candidate_count_without_probabilities(self):
        for i in range(15):
            self.ref.skills[IT][f"onet:skill:synthetic-{i}"] = ("Check source records", "", "skill")
        status, candidates = self.matcher.match(IT,"","Check source records")
        self.assertEqual(status,"needs_review")
        self.assertEqual(len(candidates),10)
        self.assertEqual(len({t.skill for t,_ in candidates}),10)

    def test_new_dictionary_preserves_phrase_provenance_and_rejects_duplicate_keys(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "requirements.jsonl"
            db_file = folder / "review.sqlite3"
            row = dict(id="r1", vacancy_id="job1", source="fixture", role=IT, area="backend",
                       text="Владение Python", priority="preferred")
            source.write_text(json.dumps(row) + "\n", encoding="utf8")
            self.assertEqual(build(db_file, self.matcher, read_requirements(source)), {"needs_review":1,"candidates":1})
            with closing(sqlite3.connect(db_file)) as db:
                self.assertEqual(db.execute("PRAGMA application_id").fetchone()[0], APP_ID)
                self.assertEqual(db.execute("SELECT original_text,priority,status FROM requirement").fetchone(),
                                 ("Владение Python","preferred","needs_review"))
                self.assertEqual(db.execute("SELECT skill_id,matching_method,reference_source FROM candidate").fetchone(),
                                 ("onet:tool:python","catalog_phrase","onet"))
            old = db_file.read_bytes()
            with self.assertRaises(ValueError):
                build(db_file, self.matcher, read_requirements(source))
            self.assertEqual(db_file.read_bytes(), old)
            source.write_text((json.dumps(row) + "\n") * 2, encoding="utf8")
            with self.assertRaises(ValueError):
                build(folder/"must-not-exist.sqlite3", self.matcher, read_requirements(source))
            self.assertFalse((folder/"must-not-exist.sqlite3").exists())
