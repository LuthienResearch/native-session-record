"""Summarize measured portions without adding overlapping durations as wall time."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from nsr_study.experiments.records import atomic_json, read_json

HERE = Path(__file__).parent
DATA = Path(os.environ.get("NSR_DATA_DIR", "/home/loon/nsr-data")).expanduser() / "runs"


def main() -> None:
    rows: list[dict[str, Any]] = []

    def add(stage: str, records: list[dict[str, Any]]) -> None:
        if records:
            rows.append(
                {
                    "portion": stage,
                    "records": len(records),
                    "started_at": min(x["started_at"] for x in records),
                    "finished_at": max(x["finished_at"] for x in records),
                    "sum_elapsed_s": sum(x["elapsed_s"] for x in records),
                    "status": "completed",
                }
            )

    add(
        "Implementation, checks, development through main freeze",
        [read_json(HERE / "preparation/implementation-timing.json")],
    )
    for stage in ["dev", "main"]:
        root = DATA / f"hello-world-4-{stage}"
        records = [read_json(p) for p in sorted((root / "trials").glob("*/result.json"))]
        add(stage + " complete subject episodes (overlap)", [r["timing"] for r in records])
        for phase in ["planning", "publication", "diagnostic"]:
            add(
                stage + " " + phase + " response windows",
                [w["timing"] for r in records for w in r["windows"] if w["phase"] == phase],
            )
        add(
            stage + " proposal sessions",
            [read_json(p) for p in (root / "proposals").glob("*/timing.json")],
        )
        add(
            stage + " adviser sessions",
            [read_json(p) for p in (root / "trials").glob("*/adviser-*/timing.json")],
        )
        add(
            stage + " dispatch/observation",
            [read_json(p) for p in (root / "trials").glob("*/timing/*.json")],
        )
    for stage in ["development", "main"]:
        add(
            stage + " report/audit replays",
            [read_json(p) for p in (HERE / stage / "timing").glob("audit-report-*.json")],
        )
    add(
        "Independent analysis/audit",
        [read_json(p) for p in (HERE / "timing").glob("independent-analysis-*.json")],
    )
    add(
        "Standalone report generation",
        [read_json(p) for p in (HERE / "timing").glob("build-report-*.json")],
    )
    atomic_json(HERE / "timing-details.json", {"rows": rows}, replace=True)
    lines = [
        "# Measured portions",
        "",
        "UTC start/end are spans across the listed records. Summed elapsed seconds overlap: "
        "do not add these rows as total wall time. Response windows measure exchange latency; "
        "auxiliary sessions also include setup/cleanup. Subject episodes include acknowledgment, "
        "snapshots and cleanup. Preparation includes development, so also overlaps its rows.",
        "",
        "| Portion | Records | UTC start | UTC finish | Summed seconds |",
        "|---|---:|---|---|---:|",
    ]
    for row in rows:
        lines.append(
            f"| {row['portion']} | {row['records']} | {row['started_at']} | "
            f"{row['finished_at']} | {row['sum_elapsed_s']:.2f} |"
        )
    lines += [
        "",
        "Each raw stage record retains its completion status. Narrative review between calls "
        "was not separately stopwatch-timed; it remains inside the wall spans. Preparation ends "
        "at the actual freeze timestamp, correcting an initial checkpoint taken shortly after "
        "main startup. See [model-only phase timings and usage](costs.json) and "
        "[main wall/concurrency summary](main/summary.json).",
        "",
    ]
    (HERE / "TIMING.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
