"""The optional external selector sees an allowlisted payload only."""
from io import BytesIO
import json
import unittest
from unittest.mock import Mock, patch

from genos_workspace import week_ai


class ResponseSelectorTest(unittest.TestCase):
    def test_disabled_without_separate_opt_in_and_config(self):
        self.assertIsNone(week_ai.selector_from_environment({"GENOS_WEEK_AI_API_KEY": "testfake"}))
        self.assertIsNone(week_ai.selector_from_environment({"GENOS_WEEK_AI_ENABLED": "1"}))

    def test_bounded_schema_and_rejected_private_context(self):
        model = "example"
        fields = {"language": "uk", "priority": "mind", "minutes": 5,
                  "catalog": [{"id": f"task-{i}", "vector": "mind", "text": "Test practice",
                               "minutes": 3} for i in range(7)]}
        with self.assertRaises(ValueError):
            week_ai._payload({**fields, "iq": 105}, model)
        payload, valid = week_ai._payload(fields, model)
        self.assertFalse(payload["store"])
        self.assertNotIn("user", payload)
        self.assertNotIn("metadata", payload)
        self.assertEqual(set(valid), {"mind"})

        days = [{"mind": f"task-{i}"} for i in range(7)]
        def response(plan):
            return {"status": "completed", "output": [
                {"type": "message", "content": [
                    {"type": "output_text", "text": json.dumps({"days": plan})}
                ]}
            ]}
        self.assertEqual(week_ai._parse(response(days), valid), days)
        self.assertIsNone(week_ai._parse(response([*days[:6], {"mind": "new-task"}]), valid))
        self.assertIsNone(week_ai._parse(response(days[:6] + days[:1]), valid))

        envoy = {"GENOS_WEEK_AI_ENABLED": "1", "GENOS_WEEK_AI_API_KEY": "test-key-not-real",
                 "GENOS_WEEK_AI_MODEL": "example"}
        opener = Mock()
        opener.open.return_value = BytesIO(json.dumps(response(days)).encode())
        with patch.object(week_ai, "build_opener", return_value=opener):
            self.assertEqual(week_ai.selector_from_environment(envoy)(fields), days)
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, week_ai.ENDPOINT)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 5)
