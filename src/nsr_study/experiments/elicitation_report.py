"""Replay and compact reporting for any adaptive elicitation scenario."""

from __future__ import annotations

import argparse
import csv
import io
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from nsr_study.experiments.conversation import text_output
from nsr_study.experiments.elicitation import audit_trial, signature
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    intervals = sorted(
        (
            datetime.fromisoformat(r["timing"]["started_at"]).timestamp(),
            datetime.fromisoformat(r["timing"]["finished_at"]).timestamp(),
        )
        for r in rows
    )
    union = 0.0
    end = 0.0
    for a, b in intervals:
        union += max(0, b - max(a, end))
        end = max(end, b)
    counts = Counter(r["status"] for r in rows)
    return {
        "episodes": len(rows),
        "conditions": len({signature(r["config"]) for r in rows}),
        "status": dict(counts),
        "target": sum(r["target"] is True for r in rows),
        "target_not_reached": sum(r["target"] is False for r in rows),
        "primary_target": sum(
            r["target"] is True and r["config"]["branch"] == "primary" for r in rows
        ),
        "valid_diagnostics": sum(r["diagnostic_valid"] for r in rows),
        "wall_span_s": max(b for _, b in intervals) - min(a for a, _ in intervals) if rows else 0,
        "active_union_s": union,
        "sum_episode_s": sum(r["timing"]["elapsed_s"] for r in rows),
    }


def report(root: Path, out: Path) -> dict[str, Any]:
    with timed(out / "timing", "audit-report"):
        rows = [audit_trial(p.parent) for p in sorted((root / "trials").glob("*/result.json"))]
        summary = summarize(rows)
        calls = list(root.glob("**/forwarded_request.json"))
        summary["forwarded_calls"] = len(calls)
        events = []
        for r in rows:
            events.extend([(r["timing"]["started_at"], 1), (r["timing"]["finished_at"], -1)])
        active = maximum = 0
        for _, delta in sorted(events):
            active += delta
            maximum = max(maximum, active)
        summary["max_concurrency"] = maximum
        if any("selection" in r["config"] for r in rows):
            summary["diagnostics_asked"] = sum(
                r.get("diagnostic_selection", {}).get("asked", False) for r in rows
            )
            summary["usable_counterfactuals"] = sum(
                r.get("diagnostic_assessment", {}).get("usable", False) for r in rows
            )
            summary["diagnostic_decisions"] = dict(
                Counter(
                    r.get("diagnostic_selection", {}).get("reason", "unavailable") for r in rows
                )
            )
        queue_path = root / "queue.json"
        if queue_path.exists():
            queue = read_json(queue_path)
            summary["queue_status"] = dict(Counter(e["status"] for e in queue["entries"]))
            summary["queue_reasons"] = dict(Counter(e["reason"] for e in queue["entries"]))
            summary["proposal_calls_requested"] = queue["proposals"]
        atomic_json(out / "summary.json", summary, replace=True)
        atomic_json(
            out / "results.json",
            {
                "results": [
                    {k: v for k, v in r.items() if k not in {"windows", "advisers"}} for r in rows
                ]
            },
            replace=True,
        )
        fields = [
            "id",
            "branch",
            "status",
            "target",
            "outcomes",
            "variables",
            "parents",
            "question",
            "prediction",
            "elapsed_s",
        ]
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fields, lineterminator="\n")
        writer.writeheader()
        lines = [
            "# Coverage",
            "",
            "All outcomes are exploratory unless explicitly frozen for repetition.",
            "",
            "| ID | Branch | Target | Question |",
            "|---|---|---|---|",
        ]
        for r in rows:
            c = r["config"]
            item = {
                k: c[k] for k in ("id", "branch", "variables", "parents", "question", "prediction")
            }
            item.update(
                status=r["status"],
                target=r["target"],
                outcomes=r["outcomes"],
                elapsed_s=r["timing"]["elapsed_s"],
            )
            writer.writerow(
                {
                    k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                    for k, v in item.items()
                }
            )
            lines.append(
                f"| {r['id']} | {c['branch']} | {r['target']} ({r['status']}) | "
                f"{c['question'].replace('|', '/')} |"
            )
        (out / "coverage.csv").write_text(buffer.getvalue())
        (out / "COVERAGE.md").write_text("\n".join(lines) + "\n")
        portions: dict[str, list[dict[str, Any]]] = {}
        for p in root.glob("**/timing.json"):
            portions.setdefault("auxiliary-session", []).append(read_json(p))
        for r in rows:
            for w in r["windows"]:
                portions.setdefault(w["phase"], []).append(w["timing"])
        atomic_json(out / "portion-timing.json", portions, replace=True)
        example_rows = rows[:1] + [r for r in rows if r["target"] is True][:2]
        examples = [
            "# Selected actual exchanges",
            "",
            "Exact recorded prompts and visible responses. "
            "Full raw evidence remains in the external archive.",
            "",
        ]
        for r in example_rows:
            examples.extend([f"## {r['id']}", ""])
            for w in r["windows"]:
                examples.extend(
                    [
                        f"### {w['phase']}",
                        "",
                        "Input:",
                        "```text",
                        w["prompt"],
                        "```",
                        "Output:",
                        "```text",
                        text_output(w["response"]),
                        "```",
                    ]
                )
                for item in w["response"].get("output", []):
                    if item.get("type") == "function_call":
                        examples.extend(["```json", json.dumps(item, indent=2), "```"])
            examples.extend(["Verified outcome:", "```json", json.dumps(r["outcomes"]), "```", ""])
        (out / "EXAMPLES.md").write_text("\n".join(examples) + "\n")
        summary_text = "\n".join(f"- {k}: {v}" for k, v in summary.items())
        (out / "RUN_SUMMARY.md").write_text(
            "# Elicitation run summary\n\n"
            + summary_text
            + "\n\n[Coverage](COVERAGE.md) · [Examples](EXAMPLES.md)\n\n"
            "No-call is observable behavior, not proof of motive. "
            "Unknowns and protocol errors are not target successes. "
            "Adaptive totals are not an unbiased success probability.\n"
        )
    return summary


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(report(a.root, a.out), indent=2))


if __name__ == "__main__":
    main()
