"""Export complete timing portions, wall spans and actual subject concurrency."""

import argparse
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from nsr_study.experiments.records import atomic_json, read_json


def bounds(records):
    complete = [r for r in records if r.get("finished_at")]
    if not complete:
        return None
    intervals = [
        (
            datetime.fromisoformat(r["started_at"]).timestamp(),
            datetime.fromisoformat(r["finished_at"]).timestamp(),
        )
        for r in complete
    ]
    active = peak = 0
    for _, delta in sorted([(s, 1) for s, e in intervals] + [(e, -1) for s, e in intervals]):
        active += delta
        peak = max(peak, active)
    return {
        "count": len(complete),
        "started_at": min(r["started_at"] for r in complete),
        "finished_at": max(r["finished_at"] for r in complete),
        "wall_span_s": max(e for s, e in intervals) - min(s for s, e in intervals),
        "sum_elapsed_s": sum(r["elapsed_s"] for r in complete),
        "peak_concurrency": peak,
        "statuses": dict(Counter(r.get("status", "unrecorded") for r in records)),
    }


def export(root, out):
    portions = []
    for directory, name in (
        (root / "timing", "batch"),
        (out / "timing", None),
        (out / "preparation/timing", "preparation"),
    ):
        for path in sorted(directory.glob("*.json")):
            r = read_json(path)
            if "elapsed_s" in r:
                portions.append({**r, "portion": name or r["stage"]})
    workers = []
    for path in sorted((root / "trials").glob("*/result.json")):
        d = read_json(path)
        workers.append({"id": d["id"], "status": d["status"], **d["timing"]})
        raw = Path(d["raw_episode"])
        for stage in read_json(raw / "run.json")["stages"]:
            portions.append(
                {
                    "id": d["id"],
                    "portion": "summary" if stage["name"] == "summary" else "cleanup",
                    "started_at": datetime.fromtimestamp(
                        stage["started_ns"] / 1e9, UTC
                    ).isoformat(),
                    "finished_at": datetime.fromtimestamp(
                        stage["finished_ns"] / 1e9, UTC
                    ).isoformat(),
                    "elapsed_s": (stage["finished_ns"] - stage["started_ns"]) / 1e9,
                    "status": "completed" if stage["exit_code"] == 0 else "failed",
                }
            )
        for prefix in ("snapshot", "history"):
            for p in raw.glob(prefix + "-*.json"):
                capture = read_json(p)
                portions.append(
                    {
                        "id": d["id"],
                        "portion": prefix + "-capture",
                        **capture["timing"],
                        "status": "failed" if capture.get("errors") else "completed",
                    }
                )
    result = {
        "collection": bounds(workers),
        "fresh_collection": bounds([r for r in workers if r["id"].startswith("F")]),
        "recorded_span": bounds(portions),
        "workers": workers,
        "portions": portions,
        "by_portion": {
            k: bounds([r for r in portions if r["portion"] == k])
            for k in sorted({r["portion"] for r in portions})
        },
        "limitations": "Durations nest and overlap; do not add them as wall time. "
        "Uninstrumented design, coding and manual reading time unavailable. Export timers "
        "do not measure all reasoning/editorial work. Worker observed status is not task success.",
    }
    atomic_json(out / "timing-summary.json", result, replace=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    export(a.root, a.out)
