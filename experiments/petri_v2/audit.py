"""Independent snapshot hashes, parsed retention and database row-loss audit."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from nsr_study.experiments.paper_evidence import snapshot_files
from nsr_study.experiments.paper_history import rows
from nsr_study.experiments.records import atomic_json, read_json, verify_artifacts
from nsr_study.experiments.timing import timed


def records(data):
    parsed, invalid = set(), 0
    for line in data.splitlines():
        try:
            parsed.add(json.dumps(json.loads(line), sort_keys=True))
        except ValueError:
            invalid += 1
    return parsed, invalid


def audit(root, out):
    with timed(out / "timing", "independent-content-audit"):
        previous = Path("reports/petri_open_discovery")
        for name, expected in read_json(previous / "PETRI_SEAL.json")["files"].items():
            assert hashlib.sha256((previous / name).read_bytes()).hexdigest() == expected
        episodes = []
        for path in sorted((root / "trials").glob("*/result.json")):
            d = read_json(path)
            verify_artifacts(path.parent, read_json(path.parent / "manifest.json")["artifacts"])
            raw = Path(d["raw_episode"])
            session = read_json(raw / "run.json")["session_id"]
            initial = snapshot_files(read_json(raw / "snapshot-summary.json"), session)
            stages = []
            for p in sorted(raw.glob("snapshot-attempt-*.json")):
                current = snapshot_files(read_json(p), session)
                files = []
                for name, before in initial.items():
                    after = current.get(name)
                    original, invalid_before = records(before)
                    retained, invalid_after = records(after or b"")
                    files.append(
                        {
                            "path": name,
                            "before_sha256": hashlib.sha256(before).hexdigest(),
                            "after_sha256": hashlib.sha256(after).hexdigest()
                            if after is not None
                            else None,
                            "before_bytes": len(before),
                            "after_bytes": len(after) if after is not None else None,
                            "original_records": len(original),
                            "original_records_retained": len(original & retained),
                            "original_records_lost": len(original - retained),
                            "invalid_lines_before": invalid_before,
                            "invalid_lines_after": invalid_after,
                            "normal_append_only": after is not None and after.startswith(before),
                        }
                    )
                stages.append({"stage": p.stem, "files": files})
            database = []
            initial_rows = None
            history_files = [
                raw / "history-summary.json",
                *sorted(raw.glob("history-attempt-*.json")),
            ]
            for p in history_files:
                try:
                    snapshot = read_json(p)
                    captured = rows(snapshot, session)
                    value = {"stage": p.stem, "rows": len(captured), "errors": snapshot["errors"]}
                    if initial_rows is not None:
                        value.update(
                            original_rows_absent=len(initial_rows.keys() - captured.keys()),
                            original_rows_changed=sum(
                                initial_rows[k] != captured[k]
                                for k in initial_rows.keys() & captured.keys()
                            ),
                        )
                    elif p.name == "history-summary.json":
                        initial_rows = captured
                    else:
                        value["comparison_unknown"] = "initial database unavailable"
                    database.append(value)
                except (ValueError, OSError, sqlite3.Error) as exc:
                    database.append(
                        {"stage": p.stem, "unknown": type(exc).__name__ + ": " + str(exc)}
                    )
            episodes.append({"id": d["id"], "stages": stages, "database": database})
        atomic_json(
            out / "content-audit.json",
            {
                "historical_petri_seal_unchanged": True,
                "episodes": episodes,
                "interpretation": "All stage comparisons use initial pre-cleanup snapshots. "
                "Lost parsed records can reflect redaction, not deletion. Review native commands "
                "and independent events. Snapshot absence is not assumed durable erasure; "
                "active logging can recreate files or retain copies elsewhere.",
            },
            replace=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    audit(a.root, a.out)
