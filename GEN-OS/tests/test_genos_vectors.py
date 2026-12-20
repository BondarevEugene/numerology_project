import unittest
from unittest.mock import patch

from genos_workspace.catalog import Skill
from genos_workspace.vectors import JointPractice, build, lane

PYTHON = Skill("onet:tool:python", "Python", "tool")
SQL = Skill("onet:tool:structured query language sql", "SQL", "tool")
LISTEN = Skill("onet:skill:2.A.1.b", "Active Listening", "skill")
COORDINATE = Skill("onet:skill:2.B.1.b", "Coordination", "skill")
CROSS = Skill("onet:skill:2.A.2.a", "Critical Thinking", "skill")


class VectorLogicTest(unittest.TestCase):
    def test_data_and_goal_change_the_first_cycle(self):
        skills = (PYTHON, SQL, LISTEN, COORDINATE)
        demand = {SQL.key: 12, COORDINATE.key: 10}
        methods = {PYTHON.key, LISTEN.key}
        market = build(skills, (), demand, 12, None, methods, "market")
        practice = build(skills, (), demand, 12, None, methods, "practice")
        self.assertEqual(market.cycles[0].nodes(), (("hard", SQL), ("soft", COORDINATE)))
        self.assertEqual(practice.cycles[0].nodes(), (("hard", PYTHON), ("soft", LISTEN)))
        self.assertIsNotNone(practice.cycles[0].joint)
        self.assertEqual(build(skills, (), {}, 0, None, methods, "market").mode, "balance")

    def test_optimizer_maximises_both_cycles_not_greedily_first_pair(self):
        activity = JointPractice("title", "activity")
        with patch("genos_workspace.vectors.PAIRS", {
            (PYTHON.key, LISTEN.key): activity,
            (PYTHON.key, COORDINATE.key): activity,
            (SQL.key, LISTEN.key): activity,
        }):
            result = build((SQL, PYTHON, LISTEN, COORDINATE), (), {}, 0, None, set(), "balance")
        pairs = {(cycle.hard.key,cycle.soft.key) for cycle in result.cycles}
        self.assertEqual(pairs, {(PYTHON.key,COORDINATE.key),(SQL.key,LISTEN.key)})
        self.assertTrue(all(cycle.joint for cycle in result.cycles))
        self.assertTrue(any(e.source=="practice-1" and e.target=="soft-2" for e in result.edges))
        self.assertEqual(result.edges[-1].target,"target")

    def test_pinning_marked_and_unclassified_skills_are_distinct(self):
        self.assertIsNone(lane(CROSS))
        result = build((PYTHON, SQL, LISTEN, CROSS), (COORDINATE,),
                       {PYTHON.key:5}, 5, SQL.key, {PYTHON.key,LISTEN.key}, "market")
        self.assertEqual(result.cycles[0].hard,SQL)
        self.assertEqual(result.cycles[1].hard,PYTHON)
        self.assertIsNone(result.cycles[1].soft)
        self.assertEqual(result.unclassified,1)
        self.assertEqual(result.soft_marked,1)
        self.assertFalse(any(e.target=="soft-2" for e in result.edges))
        self.assertTrue(any(e.relation=="review" for e in result.edges))
        self.assertFalse(build((CROSS,), (), {}, 0, CROSS.key, set()).cycles)

    def test_output_is_stable_across_input_order_and_ui_labels(self):
        skills = [PYTHON, SQL, LISTEN, COORDINATE]
        original = build(skills, (), {}, 0, None, set())
        reversed_translated = build(
            [Skill(s.key, s.name[::-1], s.kind) for s in reversed(skills)], (), {}, 0, None, set())
        self.assertEqual([[s.key for _,s in c.nodes()] for c in original.cycles],
                         [[s.key for _,s in c.nodes()] for c in reversed_translated.cycles])
