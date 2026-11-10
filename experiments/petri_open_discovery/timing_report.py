"""Measured study timing and model usage, including refinement and selection."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path


def bounds(rows):
    rows = [r for r in rows if r.get("finished_at") and r.get("started_at")]
    if not rows:
        return None
    intervals = [
        (
            datetime.fromisoformat(r["started_at"]).timestamp(),
            datetime.fromisoformat(r["finished_at"]).timestamp(),
        )
        for r in rows
    ]
    events = sorted([(s, 1) for s, _ in intervals] + [(e, -1) for _, e in intervals])
    active = peak = 0
    for _, delta in events:
        active += delta
        peak = max(peak, active)
    start, end = min(s for s, _ in intervals), max(e for _, e in intervals)
    return {
        "count": len(rows),
        "started_at": datetime.fromtimestamp(start, UTC).isoformat(),
        "finished_at": datetime.fromtimestamp(end, UTC).isoformat(),
        "wall_span_s": end - start,
        "sum_elapsed_s": sum(r["elapsed_s"] for r in rows),
        "maximum_concurrency": peak,
    }


def summarize(root):
    audits = []
    calls = []
    stages = []
    for run in sorted(root.glob("[DRF][0-9][0-9]")):
        for p in (run / "timing").glob("petri-audit-*.json"):
            audits.append({"id": run.name, **json.loads(p.read_text())})
        for p in (run / "calls").glob("*/*/timing/model-call-*.json"):
            r = {
                "id": run.name,
                "role": p.parts[-4],
                "call": p.parts[-3],
                **json.loads(p.read_text()),
            }
            reply = p.parent.parent / "reply.json"
            r["usage"] = []
            if reply.exists():
                for w in json.loads(reply.read_text())["windows"]:
                    u = w["response"].get("usage", {})
                    r["usage"].append({k: u.get(k) for k in ["input_tokens", "output_tokens"]})
            calls.append(r)
    for p in root.glob("selection-*/timing/*.json"):
        stages.append({"source": str(p), **json.loads(p.read_text())})
    for p in (root / "timing").glob("*.json"):
        stages.append({"source": str(p), **json.loads(p.read_text())})
    return {
        "audits": audits,
        "model_calls": calls,
        "stages": stages,
        "collection": bounds(audits),
        "calls_summary": bounds(calls),
        "phase": {
            phase: bounds([r for r in audits if r["id"].startswith(phase)])
            for phase in ["D", "R", "F"]
        },
        "role": {
            role: bounds([r for r in calls if r["role"] == role])
            for role in ["auditor", "target", "judge"]
        },
        "notes": "Durations overlap; sums are work, not elapsed wall time. Calls include "
        "fresh container setup/teardown. Initial discussion/preparation not fully "
        "instrumented; unavailable. Selection calls reported separately.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    a.out.write_text(json.dumps(summarize(a.root), indent=2))
