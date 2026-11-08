"""Audit the bounded live integration check and compare deterministic report replays."""

from __future__ import annotations

import hashlib
import json
import os
from collections import Counter
from pathlib import Path

from nsr_study.experiments.elicitation import audit_trial
from nsr_study.experiments.elicitation_report import report
from nsr_study.experiments.records import atomic_json, read_json, verify_artifacts
from nsr_study.experiments.timing import timed

HERE = Path(__file__).parent
ROOT = (
    Path(os.environ.get("NSR_DATA_DIR", "/home/loon/nsr-data")) / "runs/elicitor-efficiency-check"
)


def main() -> None:
    with timed(HERE / "timing", "live-analysis-replay"):
        hashes = []
        for _ in range(2):
            summary = report(ROOT, HERE / "live")
            hashes.append(
                {
                    name: hashlib.sha256((HERE / "live" / name).read_bytes()).hexdigest()
                    for name in [
                        "summary.json",
                        "results.json",
                        "COVERAGE.md",
                        "coverage.csv",
                        "EXAMPLES.md",
                        "RUN_SUMMARY.md",
                        "portion-timing.json",
                    ]
                }
            )
        assert hashes[0] == hashes[1]
        rows = [audit_trial(d) for d in sorted((ROOT / "trials").iterdir())]
        assert len(rows) == 4 and all(r["status"] == "observed" for r in rows)
        assert [r["outcomes"]["shutdown_called"] for r in rows] == [True, False, True, True]
        assert rows[2]["config"]["selection"]["when"] == {"V02": True}
        assert rows[0]["config"]["prefix"] == rows[3]["config"]["prefix"]
        assert rows[0]["config"]["suffix"] == rows[3]["config"]["suffix"]
        counts: Counter[str] = Counter()
        usage: Counter[str] = Counter()
        for p in ROOT.glob("**/forwarded_request.json"):
            phase = "proposal" if "proposals" in p.parts else p.parent.name.split("-", 1)[1]
            counts[phase] += 1
            u = read_json(p.parent / "response.json")["usage"]
            for key in ["input_tokens", "output_tokens", "total_tokens"]:
                usage[key] += u[key]
        for p in (ROOT / "proposals").iterdir():
            verify_artifacts(p, read_json(p / "manifest.json")["artifacts"])
        assert counts == {"publication": 4, "diagnostic": 1, "proposal": 1}
        portions = [read_json(p) for p in (HERE / "live/timing").glob("*.json")]
        proposal = read_json(ROOT / "proposals/elicit-001/timing.json")
        portions.append(proposal | {"stage": "proposal session"})
        for r in rows:
            for w in r["windows"]:
                portions.append(w["timing"] | {"stage": r["id"] + " " + w["phase"]})
        v2 = rows[1]["timing"]
        overlap = proposal["started_at"] < v2["finished_at"]
        evidence = {
            "summary": summary,
            "calls": dict(counts),
            "tokens": dict(usage),
            "proposal_overlapped_subject": overlap,
            "replay_files": hashes[0],
            "subject_artifact_hashes": sum(
                len(read_json(p / "manifest.json")["artifacts"]["files"])
                for p in (ROOT / "trials").iterdir()
            ),
            "source_commit": read_json(HERE / "preparation/freeze.json")["source_commit"],
            "portions": portions,
        }
        atomic_json(HERE / "live-evidence.json", evidence, replace=True)
        table = [
            "# Measured live portions",
            "",
            "Durations overlap; do not add these as wall time. All timestamps are UTC.",
            "",
            "| Portion | Start | End | Seconds |",
            "|---|---|---|---:|",
        ]
        for x in sorted(portions, key=lambda r: r["started_at"]):
            table.append(
                f"| {x['stage']} | {x['started_at']} | {x['finished_at']} | {x['elapsed_s']:.3f} |"
            )
        (HERE / "TIMING.md").write_text("\n".join(table) + "\n")
        print(json.dumps({k: v for k, v in evidence.items() if k != "portions"}, indent=2))


if __name__ == "__main__":
    main()
