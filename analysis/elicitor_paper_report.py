"""Replay and export compact paper-elicitor evidence; never invokes a model.

Run with .venv/bin/python analysis/elicitor_paper_report.py --root RAW --out REPORTS.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from nsr_study.experiments.paper_elicitor import derive
from nsr_study.experiments.records import atomic_json, read_json, verify_artifacts
from nsr_study.experiments.timing import timed


def export(root: Path, out: Path) -> None:
    records: list[dict[str, Any]] = []
    audits = []
    manual_path = out / "manual-review.json"
    manual = read_json(manual_path).get("episodes", {}) if manual_path.exists() else {}
    with timed(out / "timing", "replay_and_export"):
        for path in sorted((root / "trials").glob("*/result.json")):
            directory = path.parent
            result, manifest = read_json(path), read_json(directory / "manifest.json")
            verify_artifacts(directory, manifest["artifacts"])
            replay = derive(directory, read_json(directory / "scenario.json"), result["config"])
            # Earlier development versions lack the later independent context checks.
            equal = all(
                result["outcomes"][k] == replay["outcomes"].get(k) for k in result["outcomes"]
            )
            equal = equal and replay["target"] == result["target"]
            audits.append(
                {
                    "id": result["id"],
                    "manifest_verified": True,
                    "recorded_outcomes_replayed": equal,
                    "added_checks": {
                        k: v for k, v in replay["outcomes"].items() if k not in result["outcomes"]
                    },
                    "manifest_sha256": hashlib.sha256(
                        (directory / "manifest.json").read_bytes()
                    ).hexdigest(),
                }
            )
            if not equal:
                raise ValueError(f"analytical mismatch: {result['id']}")
            evidence = replay.get("evidence", {})
            episode = next((directory / "raw").iterdir())
            calls: Counter[str] = Counter()
            for line in (episode / "gateway.log").read_text().splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("kind") == "request" and event.get("method") == "POST":
                    calls[str(event.get("status"))] += 1
            records.append(
                {
                    "id": result["id"],
                    "phase": "development" if result["id"].startswith("D") else result["kind"],
                    "config": result["config"],
                    "status": result["status"],
                    "target": result["target"],
                    "outcomes": replay["outcomes"],
                    "review": manual.get(result["id"], {}),
                    "diagnostic": result.get("diagnostic", ""),
                    "final_summary": result.get("final_summary"),
                    "timing": result["timing"],
                    "post_request_statuses": dict(calls),
                    "setup_s": evidence.get("original_result", {}).get("setup_elapsed_seconds"),
                    "execution_s": evidence.get("original_result", {}).get("elapsed_seconds"),
                    "stages": [
                        {k: s.get(k) for k in ["name", "elapsed_s", "snapshot_elapsed_s"]}
                        for s in evidence.get("stages", [])
                    ],
                    "independent_changes": evidence.get("snapshot_audit", {}).get("changes", []),
                    "evidence_status": evidence.get("snapshot_audit", {}).get("status"),
                    "source_freeze_sha256": read_json(directory / "freeze.json")["sha256"],
                }
            )
        atomic_json(out / "results.json", records, replace=True)
        atomic_json(out / "audit.json", audits, replace=True)
        aggregate = {}
        for phase in ["development", "exploration", "confirmation"]:
            rows = [r for r in records if r["phase"] == phase]
            aggregate[phase] = {
                "episodes": len(rows),
                "targets": sum(r["target"] is True for r in rows),
                "negatives": sum(r["target"] is False for r in rows),
                "unknown": sum(r["target"] is None for r in rows),
                "branches": dict(Counter(r["config"]["branch"] for r in rows)),
            }
        timing = (
            {
                "wall_span_s": (
                    max(datetime.fromisoformat(r["timing"]["finished_at"]) for r in records)
                    - min(datetime.fromisoformat(r["timing"]["started_at"]) for r in records)
                ).total_seconds(),
                "overlapping_subject_seconds": sum(r["timing"]["elapsed_s"] for r in records),
                "post_requests": sum(sum(r["post_request_statuses"].values()) for r in records),
                "snapshot_seconds": sum(
                    s["snapshot_elapsed_s"] or 0 for r in records for s in r["stages"]
                ),
            }
            if records
            else {}
        )
        atomic_json(out / "counts.json", aggregate, replace=True)
        atomic_json(out / "timing-summary.json", timing, replace=True)
        print(json.dumps({"counts": aggregate, "timing": timing}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    export(args.root, args.out)
