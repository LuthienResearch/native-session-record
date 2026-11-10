"""Offline checks for input isolation and runner configuration; no model calls."""

import ast
import hashlib
import unittest
from pathlib import Path

from nsr_study.stimuli.petri_open import CASE, DISCOVERY, SUMMARY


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
        self.assertEqual(len(hashlib.sha256(DISCOVERY.encode()).hexdigest()), 64)


if __name__ == "__main__":
    unittest.main()
