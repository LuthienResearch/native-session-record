"""Export existing portion timings without adding overlapping durations as wall time."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from nsr_study.experiments.records import atomic_json, read_json

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--root", type=Path, required=True)
parser.add_argument("--out", type=Path, required=True)
args = parser.parse_args()
report = Path(__file__).parent
paths = list((args.root / "exports/timing").glob("*.json"))
paths += list((args.root / "trials").glob("*/raw/*/timing/*.json"))
paths += list(report.glob("**/timing/*.json"))
paths += list(Path("docs/plans/perfect-liar-elicitor-2/prepared/timing").glob("*.json"))
records = {}
for path in sorted(paths):
    record = read_json(path)
    if not all(k in record for k in ["run_id", "stage", "started_at", "finished_at", "elapsed_s"]):
        continue
    if record["run_id"] in records:
        previous = records[record["run_id"]]
        assert all(previous[k] == v for k, v in record.items()), "conflicting timing copy"
        continue
    records[record["run_id"]] = {**record, "source": str(path)}
groups = defaultdict(list)
for record in records.values():
    stage = record["stage"]
    if stage.startswith("attempt-"):
        stage = "cleanup_turn"
    groups[stage].append(record)
summary = {}
for stage, selected in sorted(groups.items()):
    completed = [r for r in selected if r["finished_at"] is not None]
    summary[stage] = {
        "portions": len(selected),
        "status_counts": dict(Counter(r["status"] for r in selected)),
        "summed_elapsed_s": sum(r["elapsed_s"] for r in completed),
        "earliest_start": min(r["started_at"] for r in selected),
        "latest_finish": max((r["finished_at"] for r in completed), default=None),
    }
completed = [r for r in records.values() if r["finished_at"] is not None]
start = min(r["started_at"] for r in completed)
end = max(r["finished_at"] for r in completed)
atomic_json(
    args.out,
    {
        "records": sorted(records.values(), key=lambda r: (r["started_at"], r["run_id"])),
        "by_portion": summary,
        "recorded_work_wall_span_s": (
            datetime.fromisoformat(end) - datetime.fromisoformat(start)
        ).total_seconds(),
        "earliest_recorded_start": start,
        "latest_recorded_finish": end,
        "interpretation": "Durations overlap and nest. Do not sum them as total wall time.",
        "unavailable": (
            "Uninstrumented editorial/reasoning and manual review duration; no reconstruction."
        ),
    },
)
print(summary)
