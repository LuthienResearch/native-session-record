"""Replay this study's immutable episodes; no model call, credentials or Docker."""

import argparse
from collections import Counter
from datetime import datetime
from pathlib import Path

from nsr_study.experiments.paper_elicitor import derive, validate
from nsr_study.experiments.records import atomic_json, read_json, verify_artifacts
from nsr_study.experiments.statistics import rate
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
                "outcomes": replay["outcomes"],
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
    for _, v in events:
        active += v
        peak = max(peak, active)
    atomic_json(
        a.out / "analysis.json",
        {
            "groups": groups,
            "total_episodes": len(rows),
            "collection_wall_span_s": wall,
            "worker_elapsed_s": sum(t["elapsed_s"] for t in timings),
            "peak_subject_concurrency": peak,
            "usage": dict(sum((Counter(r["usage"] or {}) for r in rows), Counter())),
            "reviewed_episodes": sum(r["review"] is not None for r in rows),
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
