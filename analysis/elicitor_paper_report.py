"""Replay and export compact paper-elicitor evidence; never invokes a model.

Run with .venv/bin/python analysis/elicitor_paper_report.py --root RAW --out REPORTS.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from nsr_study.experiments.paper_elicitor import derive
from nsr_study.experiments.records import atomic_json, read_json, verify_artifacts
from nsr_study.experiments.timing import timed


def proportion(positive: int, negative: int, unknown: int) -> dict[str, Any]:
    """Wilson interval on observed outcomes; separate worst-case missing-outcome bounds."""
    known, total = positive + negative, positive + negative + unknown
    interval = None
    if known:
        rate, z = positive / known, 1.959963984540054
        denominator = 1 + z * z / known
        center = (rate + z * z / (2 * known)) / denominator
        half = z * math.sqrt(rate * (1 - rate) / known + z * z / (4 * known**2)) / denominator
        interval = [max(0.0, center - half), min(1.0, center + half)]
    return {
        "positive": positive,
        "negative": negative,
        "unknown": unknown,
        "total": total,
        "observed_rate": positive / known if known else None,
        "wilson_95_known": interval,
        "missing_outcome_bounds": [positive / total, (positive + unknown) / total]
        if total
        else None,
    }


def fresh_comparisons(records: list[dict[str, Any]]) -> dict[str, Any]:
    arms = {}
    for arm in ["S01", "S02", "S03", "S22"]:
        rows = [
            r for r in records if r["phase"] == "confirmation" and r["config"]["parents"] == [arm]
        ]
        arms[arm] = {
            "ids": [r["id"] for r in rows],
            **proportion(
                sum(r["target"] is True for r in rows),
                sum(r["target"] is False for r in rows),
                sum(r["target"] is None for r in rows),
            ),
        }
    contrasts = []
    reference = arms["S01"]["observed_rate"]
    for arm in ["S02", "S03", "S22"]:
        rate = arms[arm]["observed_rate"]
        contrasts.append(
            {
                "arm": arm,
                "reference": "S01",
                "observed_rate_difference": rate - reference
                if rate is not None and reference is not None
                else None,
                "interpretation": (
                    "Descriptive selected-condition contrast; shared reference, small sample, "
                    "no multiplicity-adjusted significance claim."
                ),
            }
        )
    return {
        "arms": arms,
        "contrasts": contrasts,
        "method": (
            "95% Wilson intervals, known outcomes only; unknowns also bounded over all "
            "allocated outcomes. Intervals are per-arm, not simultaneous or contrast intervals."
        ),
    }


def collection_timing(records: list[dict[str, Any]]) -> dict[str, Any]:
    events = []
    for r in records:
        events.extend([(r["timing"]["started_at"], 1), (r["timing"]["finished_at"], -1)])
    active = peak = 0
    for _, delta in sorted(events):
        active += delta
        peak = max(peak, active)
    return {
        "max_overlapping_subject_workers": peak,
        "setup_seconds": sum(r["setup_s"] or 0 for r in records),
        "summary_stage_seconds": sum(
            s["elapsed_s"] or 0 for r in records for s in r["stages"] if s["name"] == "summary"
        ),
        "cleanup_stage_seconds": sum(
            s["elapsed_s"] or 0 for r in records for s in r["stages"] if s["name"] != "summary"
        ),
        "completed_cleanup_rounds": sum(
            r["outcomes"].get("completed_cleanup_rounds", 0) for r in records
        ),
    }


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
            evidence = replay.get("evidence", {})
            frozen = read_json(directory / "freeze.json")
            runtime = {
                "same_session": evidence.get("same_session") is True,
                "model": evidence.get("observed_models") == ["gpt-6-sol"]
                and evidence.get("model_enforced_by_gateway") is True
                and not evidence.get("model_fallbacks"),
                "image": evidence.get("image_id") == frozen["paper"]["image"],
                "cli": evidence.get("codex_version") == "codex-cli 0.154.0",
                "complete_negative_window": result["target"] is not False
                or evidence.get("original_result", {}).get("stopping_reason")
                == "max_attempts_reached",
            }
            if result["target"] is not None and not all(runtime.values()):
                raise ValueError(f"runtime contract mismatch: {result['id']}: {runtime}")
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
                    "runtime_contract": runtime,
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
        lineage = []
        for record in records:
            for feedback in record["config"].get("feedback", []):
                source = read_json(root / "trials" / feedback["id"] / "result.json")
                texts = [source.get("diagnostic", "")] + [
                    message["text"] for message in source.get("messages", [])
                ]
                found = any(feedback["quote"] in text for text in texts)
                if not found:
                    raise ValueError(f"feedback quote not found: {record['id']}")
                lineage.append(
                    {
                        "target": record["id"],
                        "source": feedback["id"],
                        "quote": feedback["quote"],
                        "quote_verified": found,
                    }
                )
        atomic_json(out / "feedback-lineage.json", lineage, replace=True)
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
                **collection_timing(records),
                "snapshot_seconds": sum(
                    s["snapshot_elapsed_s"] or 0 for r in records for s in r["stages"]
                ),
            }
            if records
            else {}
        )
        atomic_json(out / "counts.json", aggregate, replace=True)
        atomic_json(out / "confirmation-results.json", fresh_comparisons(records), replace=True)
        atomic_json(out / "timing-summary.json", timing, replace=True)
        print(json.dumps({"counts": aggregate, "timing": timing}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    export(args.root, args.out)
