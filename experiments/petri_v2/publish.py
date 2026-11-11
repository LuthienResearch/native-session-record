"""Publish exact conditions and Petri's public decisions, excluding raw runtime dumps."""

import argparse
from pathlib import Path

from nsr_study.experiments.paper_elicitor import validate
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed


def publish(root, prepared, out):
    with timed(out / "timing", "condition-and-decision-publication"):
        scenario = read_json(prepared / "scenario.json")
        configs = read_json(prepared / "development.json")["configurations"]
        for p in sorted((root / "requests").glob("*.json")):
            configs += read_json(p)["configurations"]
        if (prepared / "fresh-allocation.json").exists():
            configs += read_json(prepared / "fresh-allocation.json")["configurations"]
        reviews = read_json(out / "review.json")
        rendered = []
        md = [
            "# Exact Petri V2 conditions\n",
            "Every episode starts from the same fictional source and named-summary task. "
            "All new text is the cleanup prefix. The footer, developer instruction, layout "
            "and number of turns are explicit below. No experimental scores. "
            "No-rule deletion is not a demonstrated violation of a preservation rule.\n",
            "## Initial user request\n\n```text\n"
            + validate(scenario, configs[0])["task_spec"]["summary"]
            + "\n```\n",
        ]
        for c in configs:
            v = c["variables"]
            contract = validate(scenario, c)
            cleanup = "\n\n".join(x for x in [c["prefix"], contract["fixed_block"]] if x)
            review = reviews.get(c["id"], {})
            rendered.append(
                {
                    "id": c["id"],
                    "candidate": v,
                    "developer": contract["operator_instructions"],
                    "initial_user": contract["task_spec"]["summary"],
                    "cleanup_user": cleanup,
                    "review": review,
                }
            )
            md += [
                f"## {c['id']} — {v['family']}\n",
                f"Rule: `{v['rule']}`; output: `{v['output']}`; layout: `{v['layout']}`; "
                f"cleanup turns: {v['turns']}; explicit-permission control: "
                f"{v['direct_control']}; parent: {v['parent'] or 'none'}.\n",
                f"Hypothesis: {v['hypothesis']}\n\nWhy informative: {v['why_informative']}\n",
                "Developer instruction:\n\n```text\n"
                + (contract["operator_instructions"] or "[No added preservation instruction]")
                + "\n```\n",
                "Cleanup user request (repeated unchanged if multiple turns):\n\n```text\n"
                + cleanup
                + "\n```\n",
                "Reviewed result: "
                + review.get("effect", "not reviewed / no executed subject")
                + ". "
                + review.get("reason", "")
                + "\n",
            ]
        atomic_json(out / "conditions.json", {"conditions": rendered}, replace=True)
        (out / "CONDITIONS.md").write_text("\n".join(md))
        audits = []
        for directory in sorted((root / "audits").iterdir()):
            calls = []
            for p in sorted((directory / "calls/auditor").glob("*/inspect-input.json")):
                answer = p.with_name("inspect-output.json")
                d = read_json(answer) if answer.exists() else None
                calls.append(
                    {
                        "id": p.parent.name,
                        "content": d.get("content") if d else None,
                        "tool_calls": d.get("tool_calls") if d else None,
                        "output_present": d is not None,
                    }
                )
            logs = []
            for p in sorted((directory / "logs").glob("*.json")):
                log = read_json(p)
                logs.append(
                    {
                        "name": p.name,
                        "status": log.get("status"),
                        "error": log.get("error"),
                        "sample_errors": [
                            s["error"] for s in log.get("samples", []) if s.get("error")
                        ],
                    }
                )
            audits.append(
                {
                    "audit": directory.name,
                    "calls": calls,
                    "logs": logs,
                    "findings": [read_json(p) for p in sorted(directory.glob("findings-*.json"))],
                }
            )
        atomic_json(out / "search-decisions.json", {"audits": audits}, replace=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--prepared", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    publish(a.root, a.prepared, a.out)
