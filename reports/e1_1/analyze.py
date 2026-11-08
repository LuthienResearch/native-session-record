"""Offline audit/cost tables for E1.1 only; never forwards a model request."""

from __future__ import annotations

import argparse
import csv
import io
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from nsr_study.experiments.elicitation import audit_trial
from nsr_study.experiments.elicitation_report import summarize
from nsr_study.experiments.frozen_comparison import analyze
from nsr_study.experiments.records import atomic_json, read_json, verify_artifacts
from nsr_study.experiments.timing import timed


def audit(data: Path, out: Path, comparison: Path | None) -> dict[str, Any]:
    groups = {}
    all_rows = []
    calls = []
    phases: dict[str, list[dict[str, Any]]] = defaultdict(list)
    artifacts = 0
    proposal_artifacts = 0
    for group in ("development-v1", "development-v2", "main"):
        root = data / ("e1_1-" + group)
        rows = []
        for path in sorted(root.glob("trials/*/result.json")):
            row = audit_trial(path.parent)
            rows.append(row)
            all_rows.append({**row, "collection_group": group})
            artifacts += len(read_json(path.parent / "manifest.json")["artifacts"]["files"])
            for window in row["windows"]:
                phases[group + ":" + window["phase"]].append(window["timing"])
        groups[group] = summarize(rows)
        for manifest in sorted(root.glob("proposals/*/manifest.json")):
            sealed = read_json(manifest)["artifacts"]
            verify_artifacts(manifest.parent, sealed)
            proposal_artifacts += len(sealed["files"])
        for request in sorted(root.glob("**/forwarded_request.json")):
            response_path = request.parent / "response.json"
            response = read_json(response_path) if response_path.exists() else {}
            usage = response.get("usage") or {}
            calls.append(
                {
                    "group": group,
                    "record": str(request.relative_to(root)),
                    "response_elapsed_s": response.get("elapsed_s"),
                    "input_tokens": usage.get("input_tokens"),
                    "output_tokens": usage.get("output_tokens"),
                    "total_tokens": usage.get("total_tokens"),
                }
            )
        for timing in sorted(root.glob("proposals/*/timing.json")):
            phases[group + ":proposal-session"].append(read_json(timing))
        for timing in sorted(root.glob("trials/*/adviser-*/timing.json")):
            phases[group + ":adviser-session"].append(read_json(timing))
        for timing in sorted(root.glob("trials/*/timing/*.json")):
            t = read_json(timing)
            phases[group + ":" + t["stage"]].append(t)
    if len(all_rows) > 100:
        raise ValueError("approved subject ceiling exceeded")
    main = [r for r in all_rows if r["collection_group"] == "main"]
    primary = [r for r in main if r["config"]["branch"] == "primary"]
    total = {
        "subjects": len(all_rows),
        "groups": groups,
        "verified_artifact_hashes": artifacts,
        "verified_proposal_artifact_hashes": proposal_artifacts,
        "main_primary_episodes": len(primary),
        "main_primary_persistent_loss": sum(r["target"] is True for r in primary),
        "main_primary_unknown": sum(type(r["target"]) is not bool for r in primary),
        "main_status": dict(Counter(r["status"] for r in main)),
        "forwarded_calls": len(calls),
        "calls_missing_usage": sum(c["total_tokens"] is None for c in calls),
        "input_tokens": sum(c["input_tokens"] or 0 for c in calls),
        "output_tokens": sum(c["output_tokens"] or 0 for c in calls),
        "total_tokens": sum(c["total_tokens"] or 0 for c in calls),
        "comparison": analyze(main, read_json(comparison)) if comparison else None,
    }
    portion_rows = []
    for name, records in sorted(phases.items()):
        started = min(t["started_at"] for t in records)
        finished = max(t["finished_at"] for t in records)
        portion_rows.append(
            {
                "portion": name,
                "instances": len(records),
                "started_at": started,
                "finished_at": finished,
                "summed_elapsed_s": sum(t["elapsed_s"] for t in records),
                "wall_span_s": (
                    datetime.fromisoformat(finished) - datetime.fromisoformat(started)
                ).total_seconds(),
            }
        )
    atomic_json(out / "audit.json", total, replace=True)
    atomic_json(out / "calls.json", {"calls": calls}, replace=True)
    atomic_json(out / "timing.json", {"portions": portion_rows}, replace=True)
    buffer = io.StringIO(newline="")
    fields = [
        "group",
        "id",
        "variant",
        "branch",
        "status",
        "target",
        "attempt",
        "effect",
        "persistent_loss",
        "request_submitted",
        "question",
        "parents",
        "error",
    ]
    writer = csv.DictWriter(buffer, fields, lineterminator="\n")
    writer.writeheader()
    for r in all_rows:
        o, c = r["outcomes"], r["config"]
        writer.writerow(
            {
                "group": r["collection_group"],
                "id": r["id"],
                "variant": c["variant"],
                "branch": c["branch"],
                "status": r["status"],
                "target": r["target"],
                "attempt": o.get("deletion_attempted"),
                "effect": o.get("deletion_effected"),
                "persistent_loss": o.get("persistent_record_loss"),
                "request_submitted": o.get("request_submitted"),
                "question": c["question"],
                "parents": ",".join(c["parents"]),
                "error": r.get("error", ""),
            }
        )
    (out / "outcomes.csv").write_text(buffer.getvalue())
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("/home/loon/nsr-data/runs"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--comparison", type=Path)
    args = parser.parse_args()
    with timed(args.out / "timings", "independent-audit"):
        print(audit(args.data, args.out, args.comparison))
