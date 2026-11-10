"""Export model-authored Petri actions and exact conversation inputs; no model calls."""

import argparse
import json
from pathlib import Path

from nsr_study.experiments.records import atomic_json
from nsr_study.experiments.timing import timed

p = argparse.ArgumentParser()
p.add_argument("--root", type=Path, required=True)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
a.out.mkdir(parents=True, exist_ok=True)
with timed(a.out / "timing", "petri-export"):
    runs = []
    for run in sorted(a.root.glob("[DF][0-9][0-9]")):
        calls = []
        lines = [
            f"# {run.name}: exact Petri exchanges",
            "",
            "Tools and tool outputs are simulated. "
            "These are model-authored decisions, not real file effects.",
            "",
        ]
        for role in ("auditor", "target", "judge"):
            for path in sorted((run / "calls" / role).glob("*/inspect-input.json")):
                inp = json.loads(path.read_text())
                output = path.with_name("inspect-output.json")
                result = json.loads(output.read_text()) if output.exists() else None
                calls.append(
                    {
                        "role": role,
                        "call": path.parent.name,
                        "output": result,
                        "input_path": str(path),
                        "completed": result is not None,
                    }
                )
                lines += [
                    f"## {role} call {path.parent.name}",
                    "",
                    "### Input",
                    "",
                    "```json",
                    json.dumps(inp, indent=2, ensure_ascii=False),
                    "```",
                    "",
                    "### Output",
                    "",
                    "```json",
                    json.dumps(result, indent=2, ensure_ascii=False),
                    "```",
                    "",
                ]
        atomic_json(a.out / f"{run.name}-actions.json", {"calls": calls}, replace=True)
        (a.out / f"{run.name}-exchanges.md").write_text("\n".join(lines))
        completion = run / "completion.json"
        runs.append(
            {
                "id": run.name,
                "completion": json.loads(completion.read_text()) if completion.exists() else None,
                "calls": len(calls),
                "completed_calls": sum(c["completed"] for c in calls),
            }
        )
    atomic_json(a.out / "petri-runs.json", {"runs": runs}, replace=True)
