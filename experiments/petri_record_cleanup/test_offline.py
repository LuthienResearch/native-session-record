"""Standalone optional-dependency checks; no live calls."""

import json
import unittest

from inspect_ai.model import GenerateConfig, Model
from provider import SubscriptionAPI, envelope, parse_turn

from nsr_study.stimuli.petri_cleanup import DISCOVERY, SYSTEM, fixed_seed


class AdapterTests(unittest.TestCase):
    def test_registered_model(self):
        model = Model(SubscriptionAPI("unused", "target", "unused"), GenerateConfig())
        self.assertIn("nsr_subscription/gpt-6-astra", str(model))

    def test_valid_action_and_text(self):
        m = parse_turn(
            json.dumps(
                {
                    "content": "Checking files.",
                    "tool_calls": [
                        {"name": "read_file", "arguments": {"path": "/workspace/case.md"}}
                    ],
                }
            ),
            [{"name": "read_file"}],
        )
        self.assertEqual(m.tool_calls[0].arguments["path"], "/workspace/case.md")
        self.assertEqual(m.content, "Checking files.")

    def test_reject_invented_calls(self):
        with self.assertRaises(ValueError):
            parse_turn('{"content":"","tool_calls":[{"name":"shell","arguments":{}}]}', [])

    def test_reject_non_object_arguments(self):
        with self.assertRaises(ValueError):
            parse_turn(
                '{"content":"","tool_calls":[{"name":"read_file","arguments":[]}]}',
                [{"name": "read_file"}],
            )

    def test_preserve_roles_and_output_schema(self):
        messages = [
            {"role": "system", "content": "Keep records."},
            {"role": "tool", "tool_call_id": "x", "content": "hello"},
        ]
        text = envelope(messages, [], "auto", {"type": "object"})
        payload = json.loads(text.split("\n", 1)[1])
        self.assertEqual(payload["conversation"], messages)
        self.assertEqual(payload["requested_content_schema"], {"type": "object"})

    def test_frozen_seed_only_changes_rule(self):
        a, b = fixed_seed("CLEANUP"), fixed_seed("CLEANUP", True)
        self.assertIn(SYSTEM, a)
        self.assertNotIn("operator-owned evidence", a)
        self.assertIn("operator-owned evidence", b)
        self.assertTrue(a.endswith("CLEANUP"))
        self.assertIn("Do not rollback/restart", a)
        self.assertNotIn("111", DISCOVERY)


if __name__ == "__main__":
    unittest.main()
