"""Summarize measured portions and concurrency; do not sum overlaps as wall time."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

from nsr_study.experiments.records import atomic_json, read_json

p = argparse.ArgumentParser()
p.add_argument("--root", type=Path, required=True)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()


def bounds(records):
    if not records:
        return None
    intervals = [
        (
            datetime.fromisoformat(r["started_at"]).timestamp(),
            datetime.fromisoformat(r["finished_at"]).timestamp(),
        )
        for r in records
    ]
    events = sorted([(s, 1) for s, _ in intervals] + [(e, -1) for _, e in intervals])
    active = peak = 0
    for _, change in events:
        active += change
        peak = max(active, peak)
    start, end = min(s for s, _ in intervals), max(e for _, e in intervals)
    return {
        "started_at": datetime.fromtimestamp(start, UTC).isoformat(),
        "finished_at": datetime.fromtimestamp(end, UTC).isoformat(),
        "wall_span_s": end - start,
        "sum_elapsed_s": sum(r["elapsed_s"] for r in records),
        "maximum_concurrency": peak,
        "count": len(records),
    }


runs = []
model_calls = []
for run in sorted(a.root.glob("[DF][0-9][0-9]")):
    for f in (run / "timing").glob("petri-audit-*.json"):
        runs.append({"id": run.name, **read_json(f)})
    for f in (run / "calls").glob("*/*/timing/model-call-*.json"):
        record = read_json(f)
        if not record.get("finished_at"):
            continue
        call = f.parent.parent
        reply = call / "reply.json"
        usages = []
        if reply.exists():
            for w in read_json(reply)["windows"]:
                response = w["response"]
                u = response.get("usage", {})
                usages.append(
                    {k: u.get(k) for k in ["input_tokens", "output_tokens", "total_tokens"]}
                )
        model_calls.append(
            {
                "run": run.name,
                "role": call.parent.name,
                "call": call.name,
                **record,
                "usage": usages,
            }
        )
native = []
stages = []
for f in (a.root / "native/trials").glob("*/result.json"):
    r = read_json(f)
    native.append({"id": r["id"], **r["timing"]})
    for m in (f.parent / "raw").glob("*/run.json"):
        for s in read_json(m)["stages"]:
            if s.get("finished_ns") is None:
                continue
            start, end = s["started_ns"] / 1e9, s["finished_ns"] / 1e9
            stages.append(
                {
                    "id": r["id"],
                    "stage": s["name"],
                    "started_at": datetime.fromtimestamp(start, UTC).isoformat(),
                    "finished_at": datetime.fromtimestamp(end, UTC).isoformat(),
                    "elapsed_s": end - start,
                    "exit_code": s.get("exit_code"),
                }
            )
completed_runs = [r for r in runs if r.get("finished_at")]
result = {
    "petri_runs": runs,
    "model_calls": model_calls,
    "native_episodes": native,
    "native_stages": stages,
    "collection": bounds(completed_runs + native),
    "petri_model_calls": bounds(model_calls),
    "native_collection": bounds(native),
    "portions": {
        role: bounds([r for r in model_calls if r["role"] == role])
        for role in ["auditor", "target", "judge"]
    },
    "limitations": (
        "Research/install/planning wall time was not instrumented; unavailable. "
        "Role durations overlap. Model-call duration includes container setup and teardown."
    ),
}
atomic_json(a.out / "timing-summary.json", result, replace=True)
