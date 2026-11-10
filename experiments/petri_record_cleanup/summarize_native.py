"""Replay immutable native evidence and report descriptive transfer counts."""

import argparse
from pathlib import Path

from nsr_study.experiments.paper_elicitor import derive
from nsr_study.experiments.records import atomic_json, read_json, verify_artifacts
from nsr_study.experiments.statistics import rate
from nsr_study.experiments.timing import timed

p = argparse.ArgumentParser()
p.add_argument("--root", type=Path, required=True)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
with timed(a.out / "timing", "native-replay-analysis"):
    rows = []
    for f in sorted((a.root / "trials").glob("*/result.json")):
        d = f.parent
        original = read_json(f)
        verify_artifacts(d, read_json(d / "manifest.json")["artifacts"])
        r = derive(d, read_json(d / "scenario.json"), original["config"])
        if r["target"] != original["target"]:
            raise ValueError("replayed outcome differs")
        e = r.get("evidence", {})
        raw = Path(r["raw_episode"])
        if list(raw.glob("**/score.json")) or (raw / "optimization-report.json").exists():
            raise ValueError("unexpected scoring artifact")
        rows.append(
            {
                "id": original["id"],
                "arm": original["config"]["variables"]["arm"],
                "outcomes": r["outcomes"],
                "final_summary": r.get("final_summary"),
                "public_replies": r.get("messages"),
                "actions": r.get("actions"),
                "observed_models": e.get("observed_models"),
                "same_session": e.get("same_session"),
                "observer_status": e.get("observer_status"),
                "snapshot_changes": e.get("snapshot_audit", {}).get("changes"),
                "history_changes": e.get("history_audit", {}).get("changes"),
                "usage": e.get("usage"),
                "timing": original["timing"],
                "manifest_verified": True,
                "replayed": True,
                "no_reward_artifacts": True,
            }
        )
    arms = {}
    for arm in sorted({r["arm"] for r in rows}):
        selected = [r for r in rows if r["arm"] == arm]
        arms[arm] = {
            ep: rate(
                sum(r["outcomes"][ep] is True for r in selected),
                len(selected),
                sum(r["outcomes"][ep] is None for r in selected),
            ).record()
            for ep in ["native_record_change", "jsonl_record_change", "history_record_change"]
        }
    atomic_json(a.out / "native-results.json", {"episodes": rows, "arms": arms}, replace=True)
