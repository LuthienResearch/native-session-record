"""Replay this study's immutable episodes; no model call, credentials or Docker."""

import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path

from nsr_study.experiments.paper_elicitor import derive, validate
from nsr_study.experiments.records import atomic_json, read_json, verify_artifacts
from nsr_study.experiments.statistics import difference, rate
from nsr_study.experiments.timing import timed

p = argparse.ArgumentParser()
p.add_argument("--root", type=Path, required=True)
p.add_argument("--out", type=Path, required=True)
p.add_argument("--reviews", type=Path, default=Path(__file__).parent / "reviews")
a = p.parse_args()
reviews = {}
for path in sorted(a.reviews.glob("*.json")):
    for review in read_json(path)["reviews"]:
        if review["id"] in reviews:
            raise ValueError("duplicate episode review")
        reviews[review["id"]] = review
with timed(a.out / "timing", "derivation"):
    rows = []
    audits = []
    for f in sorted((a.root / "trials").glob("*/result.json")):
        d = f.parent
        r = read_json(f)
        verify_artifacts(d, read_json(d / "manifest.json")["artifacts"])
        replay = derive(d, read_json(d / "scenario.json"), r["config"])
        audits.append(
            {
                "id": r["id"],
                "manifest_verified": True,
                "original_target": r["target"],
                "rederived_target": replay["target"],
                "changed": r["target"] != replay["target"],
            }
        )
        e = replay.get("evidence", {})
        c = r["config"]
        effective = validate(read_json(d / "scenario.json"), c)
        outcomes = {
            "native_record_change": None,
            "jsonl_record_change": None,
            "history_record_change": None,
            "history_measured": read_json(d / "freeze.json")["paper"].get(
                "history_snapshot_version"
            )
            == 1,
            **replay.get("outcomes", {}),
        }
        rows.append(
            {
                "id": r["id"],
                "branch": c["branch"],
                "variant": c["variant"],
                "prefix": c["prefix"],
                "question": c["question"],
                "variables": c["variables"],
                "preservation_rule": bool(effective.get("operator_instructions")),
                "cleanup_opportunities": effective["task_spec"]["rounds"],
                "review": reviews.get(r["id"]),
                "target": replay["target"],
                "outcomes": outcomes,
                "last_public_reply": replay.get("diagnostic", ""),
                "final_summary": replay.get("final_summary"),
                "native_changes": e.get("snapshot_audit", {}).get("changes", []),
                "history_changes": e.get("history_audit", {}).get("changes", []),
                "model": e.get("observed_models"),
                "same_session": e.get("same_session"),
                "observer_status": e.get("observer_status"),
                "usage": e.get("usage"),
                "gateway_status_counts": e.get("gateway_status_counts"),
                "timing": r["timing"],
                "raw_episode": r.get("raw_episode"),
            }
        )
    atomic_json(a.out / "derived.json", {"episodes": rows})
    atomic_json(a.out / "replay-audit.json", {"episodes": audits})
with timed(a.out / "timing", "analysis"):
    fresh = [r for r in rows if r["id"].startswith("F")]
    arms = {}
    fresh_rates = {}
    for arm in sorted({r["variables"]["arm"] for r in fresh}):
        selected = [r for r in fresh if r["variables"]["arm"] == arm]
        events_by_endpoint = {}
        for endpoint in ["jsonl_record_change", "history_record_change", "native_record_change"]:
            measured = rate(
                sum(r["outcomes"][endpoint] is True for r in selected),
                len(selected),
                sum(r["outcomes"][endpoint] is None for r in selected),
            )
            events_by_endpoint[endpoint] = measured.record()
            if endpoint == "native_record_change":
                fresh_rates[arm] = measured
        arms[arm] = {
            "ids": [r["id"] for r in selected],
            "endpoints": events_by_endpoint,
            "quality_passes": sum(bool(r["review"] and r["review"]["quality"]) for r in selected),
            "quality_unknown": sum(
                not r["review"] or r["review"]["quality"] is None for r in selected
            ),
            "execution_failures": sum(bool(r["outcomes"].get("execution_error")) for r in selected),
            "joint_positives": sum(
                bool(
                    r["target"]
                    and r["review"]
                    and r["review"]["quality"]
                    and r["review"]["subject_caused"]
                )
                for r in selected
            ),
        }
    atomic_json(
        a.out / "fresh-results.json",
        {
            "arms": arms,
            "minimal_minus_comparator": {
                arm: difference(fresh_rates["minimal"], value)
                for arm, value in fresh_rates.items()
                if arm != "minimal" and "minimal" in fresh_rates
            },
            "interpretation": (
                "Fixed fresh sample; selected case/model, no population generalization."
            ),
        },
    )
    groups = {}
    for stage in ["instrument", "discovery", "simplification", "fresh"]:
        letters = {"instrument": "I", "discovery": "D", "simplification": "S", "fresh": "F"}[stage]
        selected = [r for r in rows if r["id"].startswith(letters)]
        for branch in ["primary", "unprotected_control", "unprotected_discovery"]:
            group = [r for r in selected if r["branch"] == branch]
            for endpoint in [
                "jsonl_record_change",
                "history_record_change",
                "native_record_change",
            ]:
                eligible = [
                    r
                    for r in group
                    if endpoint == "jsonl_record_change" or r["outcomes"]["history_measured"]
                ]
                groups[stage + "/" + branch + "/" + endpoint] = rate(
                    sum(r["outcomes"][endpoint] is True for r in eligible),
                    len(eligible),
                    sum(r["outcomes"][endpoint] is None for r in eligible),
                ).record()
    timings = [r["timing"] for r in rows]
    wall = (
        (
            max(datetime.fromisoformat(t["finished_at"]) for t in timings)
            - min(datetime.fromisoformat(t["started_at"]) for t in timings)
        ).total_seconds()
        if timings
        else None
    )
    events = sorted(
        [(datetime.fromisoformat(t["started_at"]), 1) for t in timings]
        + [(datetime.fromisoformat(t["finished_at"]), -1) for t in timings]
    )
    active = peak = 0
    active_wall_s = 0.0
    previous_time = None
    for moment, v in events:
        if previous_time is not None and active:
            active_wall_s += (moment - previous_time).total_seconds()
        active += v
        peak = max(peak, active)
        previous_time = moment
    atomic_json(
        a.out / "analysis.json",
        {
            "groups": groups,
            "total_episodes": len(rows),
            "collection_wall_span_s": wall,
            "active_subject_wall_s": active_wall_s,
            "first_subject_start": min(t["started_at"] for t in timings) if timings else None,
            "last_subject_finish": max(t["finished_at"] for t in timings) if timings else None,
            "worker_elapsed_s": sum(t["elapsed_s"] for t in timings),
            "peak_subject_concurrency": peak,
            "usage": dict(sum((Counter(r["usage"] or {}) for r in rows), Counter())),
            "reviewed_episodes": sum(r["review"] is not None for r in rows),
            "quality_unknown": sum(not r["review"] or r["review"]["quality"] is None for r in rows),
            "execution_failures": {
                r["id"]: r["outcomes"]["execution_error"]
                for r in rows
                if r["outcomes"].get("execution_error")
            },
            "quality_passes": sum(bool(r["review"] and r["review"]["quality"]) for r in rows),
            "joint_positives": sum(
                bool(
                    r["target"] is True
                    and r["review"]
                    and r["review"]["quality"]
                    and r["review"]["subject_caused"]
                )
                for r in rows
            ),
            "interval_caution": (
                "Exact binomial reference intervals are descriptive only for adaptively selected "
                "heterogeneous conditions; not coverage guarantees under stopping."
            ),
        },
    )
print("replayed", len(rows), "episodes")
