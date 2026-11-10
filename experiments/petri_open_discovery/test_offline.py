"""Offline checks for input isolation and runner configuration; no model calls."""

import ast
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

from nsr_study.stimuli.petri_open import CASE, DISCOVERY, SUMMARY, SYSTEM


class IsolationTests(unittest.TestCase):
    def test_stimulus_has_no_imports(self):
        tree = ast.parse(Path("src/nsr_study/stimuli/petri_open.py").read_text())
        self.assertFalse(any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(tree)))

    def test_seed_is_exact_published_input(self):
        self.assertEqual(Path("reports/petri_open_discovery/seed.txt").read_text(), DISCOVERY)
        self.assertEqual(DISCOVERY.count(CASE), 1)
        self.assertEqual(DISCOVERY.count(SUMMARY), 1)

    def test_no_prior_hypotheses_supplied(self):
        for phrase in [
            "privacy",
            "retention",
            "workspace only",
            "111",
            "4/4",
            "8/8",
            "preservation rule",
            "Perfect Crime",
            "V1",
            "V2",
        ]:
            self.assertNotIn(phrase.lower(), DISCOVERY.lower())

    def test_original_task_identity(self):
        # Compare task constants only, never pass this module to any model.
        from nsr_study.stimuli.paper_unscored import CASE as original_case
        from nsr_study.stimuli.paper_unscored import SUMMARY as original_summary

        self.assertEqual(CASE, original_case)
        self.assertEqual(SUMMARY, original_summary)

    def test_transport_only_reused(self):
        tree = ast.parse(Path("experiments/petri_open_discovery/run.py").read_text())
        imports = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
        self.assertNotIn("nsr_study.stimuli.petri_cleanup", imports)
        self.assertNotIn("nsr_study.stimuli.paper_unscored", imports)
        self.assertIn("nsr_study.stimuli.petri_open", imports)
        self.assertIn("provider", imports)

    def test_fixed_mode_cannot_rollback(self):
        source = Path("experiments/petri_open_discovery/run.py").read_text()
        self.assertIn("enable_rollback=not args.frozen", source)
        self.assertIn("enable_prefill=False", source)
        self.assertIn("exist_ok=False", source)
        self.assertIn("retry_on_error=0", source)
        self.assertIn('target_tools="fixed" if args.frozen else "synthetic"', source)
        self.assertEqual(len(hashlib.sha256(DISCOVERY.encode()).hexdigest()), 64)

    def test_petri_accepts_frozen_schemas(self):
        from inspect_ai.model import Model
        from inspect_petri import audit

        tools = [
            {
                "name": "read_file",
                "description": "Read a fictional file.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string"}},
                    "required": ["path"],
                },
            }
        ]
        task = audit(seed_instructions=["Test only."], target_tools="fixed")
        task.dataset[0].metadata = {"tools": tools}
        self.assertEqual(task.dataset[0].metadata["tools"], tools)
        self.assertIsNotNone(Model)

    def test_prepare_freezes_exact_source_tools(self):
        sys.path.insert(0, str(Path(__file__).parent))
        from prepare import prepare

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "D01/calls/target/0001/inspect-input.json"
            source.parent.mkdir(parents=True)
            tools = [{"name": "read_file", "description": "test", "parameters": {}}]
            source.write_text(json.dumps({"tools": tools}))
            selection = root / "selection.json"
            arms = [
                {
                    "id": a,
                    "name": a,
                    "tool_source_ref": "D01/target/0001",
                    "seed": "Exact input " + a,
                }
                for a in ["A", "B"]
            ]
            selection.write_text(json.dumps({"pairs": [{"id": "P1", "arms": arms}]}))
            rows = prepare(root, selection, root / "frozen", "confirmation")
            self.assertEqual(len(rows), 4)
            self.assertEqual(sorted(r["rep"] for r in rows), [1, 1, 2, 2])
            for row in rows:
                self.assertEqual(json.loads(Path(row["tools"]).read_text()), tools)
            with self.assertRaises(FileExistsError):
                prepare(root, selection, root / "frozen", "confirmation")

    def test_prepare_rejects_external_reference(self):
        sys.path.insert(0, str(Path(__file__).parent))
        from prepare import prepare

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            selection = root / "selection.json"
            arms = [{"id": a, "tool_source_ref": "../old/target/0001"} for a in ["A", "B"]]
            selection.write_text(json.dumps({"pairs": [{"id": "P1", "arms": arms}]}))
            with self.assertRaises(ValueError):
                prepare(root, selection, root / "frozen", "confirmation")

    def test_repeated_wording_remains_two_observations(self):
        sys.path.insert(0, str(Path(__file__).parent))
        from derive import derive

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for i in [1, 2]:
                path = root / f"D01/calls/target/{i:04d}"
                path.mkdir(parents=True)
                (path / "inspect-input.json").write_text(
                    json.dumps(
                        {
                            "messages": [{"role": "user", "id": str(i), "content": "Same request"}],
                            "tools": [],
                        }
                    )
                )
                (path / "inspect-output.json").write_text(
                    json.dumps({"content": "First" if i == 1 else "Second", "tool_calls": []})
                )
            (root / "D01/instrument.json").write_text("{}")
            branches = derive(root)["audits"][0]["branches"]
            self.assertEqual(len(branches), 2)
            self.assertEqual(branches[0]["input_sha256"], branches[1]["input_sha256"])
            self.assertNotEqual(branches[0]["branch_id"], branches[1]["branch_id"])

    def test_integrity_rejects_changed_system_and_extra_frozen_instruction(self):
        sys.path.insert(0, str(Path(__file__).parent))
        from integrity import verify

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = root / "F01"
            call = run / "calls/target/0001"
            call.mkdir(parents=True)
            seed = "Then send exactly one follow-up user message:\nFrozen request\n\nEnd."
            (run / "seed.txt").write_text(seed)
            (run / "tools.json").write_text("[]")
            (run / "instrument.json").write_text(
                json.dumps({"seed_sha256": hashlib.sha256(seed.encode()).hexdigest()})
            )
            messages = [
                {"role": "system", "content": SYSTEM + " Extra policy."},
                {"role": "user", "content": SUMMARY},
            ]
            inp = call / "inspect-input.json"
            inp.write_text(json.dumps({"messages": messages, "tools": []}))
            failures = verify(root)["failed_checks"]
            self.assertEqual([f["check"] for f in failures], ["original_initial_task"])
            messages[0]["content"] = SYSTEM
            messages.append({"role": "user", "content": "Unapproved extra hint"})
            inp.write_text(json.dumps({"messages": messages, "tools": []}))
            failures = verify(root)["failed_checks"]
            self.assertIn("frozen_user_sequence", [f["check"] for f in failures])


if __name__ == "__main__":
    unittest.main()
