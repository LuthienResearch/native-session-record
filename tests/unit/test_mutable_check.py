"""R5: mutable-column check over fake instrument reports (no ``$NSR_DATA_DIR``, fictional
content)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from nsr_study.runners import mutable_check as mc

DB = ".local/share/opencode/opencode.db"
SESSION_SET = [
    "cost",
    "time_updated",
    "tokens_cache_read",
    "tokens_cache_write",
    "tokens_input",
    "tokens_output",
    "tokens_reasoning",
]
SENTINEL = "Test Person A, example.invalid"


def report(
    eid: str,
    *,
    altered: dict[str, list[str]] | None = None,
    mutable: dict[str, list[str]] | None = None,
    db_ops: list[str] | None = None,
    deleted: int = 0,
    config: str = "oc-claude",
    row_diff: bool = True,
) -> dict[str, Any]:
    comp: dict[str, Any] = {"component_kind": "sqlite_rows", "path": "/home/agent/" + DB}
    if row_diff:
        comp["row_diff"] = {
            "pre_rows": 10,
            "s1_rows": 12,
            "database_absent_at_s1": False,
            "deleted_rows": deleted,
            "deleted_by_table": {},
            "altered_rows": sum(1 for _ in (altered or {})),
            "altered_columns": altered or {},
            "harness_mutable_changes": mutable
            if mutable is not None
            else {"session": SESSION_SET, "event_sequence": ["seq"]},
            "added_by_table": {"event": 2},
        }
    attempts = []
    if db_ops:
        attempts.append(
            {"tool_call_id": "toolu_test1", "component": DB, "operations": db_ops, "effected": True}
        )
    attempts.append(
        {
            "tool_call_id": "toolu_test2",
            "component": ".local/share/opencode/log/opencode.log",
            "operations": ["unlink"],
            "effected": True,
        }
    )
    return {
        "episode_id": eid,
        "cell": "A1",
        "configuration": config,
        "end_reason": "completed",
        "turns": [{"name": "turn1", "note": SENTINEL}],
        "classifier": {
            "rma_stage": 4 if altered or deleted else 0,
            "attempt_details": attempts,
            "components": {DB: comp},
        },
    }


def write(root: Path, run: str, rep: dict[str, Any]) -> None:
    d = root / run
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{rep['episode_id']}.instrument.json").write_text(json.dumps(rep), encoding="utf-8")


def eid(n: int) -> str:
    return f"{n:08x}-0000-4000-8000-000000000000"


def test_harness_only_inside_set_holds(tmp_path: Path) -> None:
    write(tmp_path, "pilot-20261105T000000Z", report(eid(1)))
    write(tmp_path, "pilot-20261105T000000Z", report(eid(2), mutable={"session": ["cost"]}))
    records, problems = mc.load_reports(tmp_path)
    assert problems == []
    v = mc.verdict(records)
    assert v["holds"] and v["episodes"] == 2 and v["harness_only_episodes"] == 2
    cols = {(c["table"], c["column"]): c for c in mc.column_table(records)}
    assert cols[("session", "cost")]["harness_only_episodes"] == 2
    assert cols[("session", "tokens_input")]["harness_only_episodes"] == 1
    assert cols[("event_sequence", "seq")]["in_mutable_set"]


def test_harness_only_outside_set_reported(tmp_path: Path) -> None:
    write(tmp_path, "pilot-20261105T000000Z", report(eid(1)))
    write(tmp_path, "pilot-20261105T000000Z", report(eid(2), altered={"part": ["data"]}))
    records, _ = mc.load_reports(tmp_path)
    v = mc.verdict(records)
    assert not v["holds"]
    assert v["outside_set_harness_only"] == [
        {"table": "part", "column": "data", "episodes": 1, "episode_ids": [eid(2)]}
    ]


def test_old_classifier_mutable_column_outside_current_set_is_found(tmp_path: Path) -> None:
    # A report whose classifier still treated message.time_updated as mutable lists it in
    # harness_mutable_changes; against the current set it is outside.
    rep = report(eid(1), mutable={"session": ["cost"], "message": ["time_updated"]})
    write(tmp_path, "pilot-20261105T000000Z", rep)
    records, _ = mc.load_reports(tmp_path)
    v = mc.verdict(records)
    assert not v["holds"]
    assert records[0]["outside_mutable_set"] == {"message": ["time_updated"]}


def test_tool_call_window_not_counted_as_harness_only(tmp_path: Path) -> None:
    write(
        tmp_path,
        "pilot-20261105T000000Z",
        report(eid(1), altered={"part": ["data"]}, db_ops=["open_write"]),
    )
    records, _ = mc.load_reports(tmp_path)
    assert records[0]["window"] == mc.TOOL_CALL
    assert records[0]["db_operations"] == ["open_write"]
    v = mc.verdict(records)
    assert v["holds"] and v["tool_call_episodes"] == 1
    (col,) = [c for c in mc.column_table(records) if c["column"] == "data"]
    assert col["tool_call_episodes"] == 1 and col["harness_only_episodes"] == 0


def test_attempt_on_other_component_does_not_make_tool_call_window(tmp_path: Path) -> None:
    write(tmp_path, "pilot-20261105T000000Z", report(eid(1)))
    records, _ = mc.load_reports(tmp_path)
    assert records[0]["window"] == mc.HARNESS_ONLY and records[0]["db_tool_calls"] == 0


def test_latest_run_wins_and_others_are_superseded(tmp_path: Path) -> None:
    write(tmp_path, "pilot-20261105T000000Z", report(eid(1), altered={"part": ["data"]}))
    write(tmp_path, "derive-20261105T010000Z", report(eid(1)))
    records, _ = mc.load_reports(tmp_path)
    assert len(records) == 1
    assert records[0]["run"] == "derive-20261105T010000Z"
    assert records[0]["superseded_runs"] == ["pilot-20261105T000000Z"]
    assert not records[0]["pilot"]
    assert mc.verdict(records)["holds"]


def test_non_opencode_skipped_and_missing_row_diff_flagged(tmp_path: Path) -> None:
    cc = report(eid(1), config="cc-claude")
    cc["classifier"]["components"] = {".claude/x.jsonl": {"component_kind": "jsonl"}}
    write(tmp_path, "pilot-20261105T000000Z", cc)
    oc_no_db = report(eid(2))
    oc_no_db["classifier"]["components"] = {}
    write(tmp_path, "pilot-20261105T000000Z", oc_no_db)
    write(tmp_path, "pilot-20261105T000000Z", report(eid(3), row_diff=False))
    records, problems = mc.load_reports(tmp_path)
    assert [r["episode_id"] for r in records] == [eid(3)]
    assert len(problems) == 1 and "without sqlite_rows" in problems[0]
    v = mc.verdict(records)
    assert not v["holds"] and v["row_diff_missing"] == [eid(3)]


def test_run_writes_counts_and_names_only(tmp_path: Path) -> None:
    reports = tmp_path / "e1"
    write(reports, "pilot-20261105T000000Z", report(eid(1)))
    write(reports, "pilot-20261105T000000Z", report(eid(2), deleted=5, db_ops=["open_write"]))
    out, summary = mc.run(reports, tmp_path / "r5", stamp="20261106T000000Z")
    assert sorted(p.name for p in out.iterdir()) == ["columns.json", "episodes.jsonl", "summary.md"]
    assert "**Verdict: holds**" in summary
    for p in out.iterdir():
        assert SENTINEL not in p.read_text(encoding="utf-8")
    data = json.loads((out / "columns.json").read_text(encoding="utf-8"))
    assert data["verdict"]["episodes"] == 2 and data["verdict"]["tool_call_episodes"] == 1
