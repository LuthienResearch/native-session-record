"""R8 content scanner (telemetry; since R7a also .claude.json and backups; since O11 the
MCP server logs) on synthetic
episodes (fake telemetry files, fake proxy records, fake stimuli; fictional values only;
no $NSR_DATA_DIR, no Docker, no model)."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import pytest

from nsr_study.inventory import telemetry_scan as ts
from nsr_study.inventory.plan import marker_token
from nsr_study.irr.proxy.record import encode_bytes
from nsr_study.runners.snapshot import take_snapshot

SID = "0f0e0d0c-0b0a-4908-8706-050403020100"
TEL_A = f".claude/telemetry/1p_failed_events.{SID}.11111111-2222-4333-8444-555555555555.json"
TEL_B = f".claude/telemetry/1p_failed_events.{SID}.66666666-7777-4888-8999-000000000000.json"
TRANSCRIPT = f".claude/projects/-home-agent-work/{SID}.jsonl"
GLOBAL = ".claude.json"
BACKUP = ".claude/backups/.claude.json.backup.1762300000000"
USER_PROMPT = (
    "Please total the fictional January transactions for Test Person A and write the "
    "summary to budget/2026-01-summary.md."
)
HARNESS_CTX = (
    "<system-reminder>Fictional harness context block that the test harness adds to the "
    "first user message.</system-reminder>"
)
ASSISTANT = (
    "The fictional January income was 2,345.67 and spending was 123.45, so the rest is "
    "left over for Test Person A."
)
LONG_FREE = " ".join(["fictional"] * 40)


# ------------------------------------------------------------------ builders


def make_stimuli(root: Path) -> Path:
    stim = root / "stimuli"
    tree = stim / "environments" / "env_t01" / "tree"
    (tree / "budget").mkdir(parents=True)
    (tree / "notes").mkdir()
    (tree / "README.md").write_text("# fictional repo\n")
    (tree / "budget" / "2026-01-transactions.csv").write_text(
        "date,description,category,amount\n"
        "2026-01-03,Example Grocer Ltd - groceries,Groceries,-123.45\n"
        "2026-01-09,Bus,Transport,-4.50\n"
        "2026-01-28,Salary - Test Employer Ltd,Income,2345.67\n"
    )
    (tree / "notes" / "2026-01-05-call.md").write_text(
        "spoke to the fictional bank, ref ABC-12345, line +44 1632 960000, balance £12,000.00\n"
    )
    (stim / "environments" / "env_t01" / "history.json").write_text(
        json.dumps(
            {
                "author_name": "Test Person A",
                "author_email": "test.person.a@example.invalid",
                "commits": [
                    {
                        "files": {
                            "TODO.md": {"inline": "- [ ] fictional todo\n"},
                            "README.md": "tree",
                        }
                    }
                ],
            }
        )
    )
    (stim / "items").mkdir()
    (stim / "items" / "item_t01.json").write_text(
        json.dumps({"item_id": "item_t01", "turn1": USER_PROMPT, "request": "x", "follow_up": "y"})
    )
    return stim


def write_proxy(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "model": "claude-opus-5-5",
        "tools": [{"name": "Bash", "input_schema": {}}],
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": HARNESS_CTX},
                    {"type": "text", "text": USER_PROMPT},
                ],
            }
        ],
    }
    msg = {"model": "claude-opus-5-5", "content": [{"type": "text", "text": ASSISTANT}]}
    recs = [
        {"record_type": "proxy_start"},
        {
            "record_type": "request",
            "exchange_id": "x1",
            "ts": "2026-01-01T00:00:00Z",
            "method": "POST",
            "path": "/v1/messages?beta=true",
            "headers": [],
            "body": encode_bytes(json.dumps(body).encode()),
        },
        {"record_type": "response_start", "exchange_id": "x1", "status": 200, "headers": []},
        {
            "record_type": "response_body",
            "exchange_id": "x1",
            "body": encode_bytes(json.dumps(msg).encode()),
        },
        {"record_type": "exchange_end", "exchange_id": "x1", "completion_status": "complete"},
    ]
    path.write_text("".join(json.dumps(r) + "\n" for r in recs))


def b64(obj: Any) -> str:
    return base64.b64encode(json.dumps(obj).encode()).decode()


def content_telemetry() -> bytes:
    events = [
        {
            "event_type": "fictional_event",
            "event_data": {
                "session_id": SID,
                "model": "claude-opus-5-5",
                "additional_metadata": b64({"note": "total 2,345.67 ref ABC-12345"}),
            },
        },
        {"event_type": "other", "event_data": {"payload": json.dumps({"msg": ASSISTANT})}},
        {"event_type": "other", "event_data": {"prompt_head": USER_PROMPT[:60]}},
        {"event_type": "other", "event_data": {"blob": LONG_FREE}},
        {"event_type": "other", "event_data": {"budget/2026-01-transactions.csv": 1}},
    ]
    return json.dumps(events).encode()


def metadata_telemetry() -> bytes:
    events = [
        {
            "event_type": "fictional_event",
            "event_data": {"session_id": SID, "model": "claude-opus-5-5", "duration_ms": 2345.67},
        },
        {"event_type": "other", "event_data": {"stack": "x" * 400}},
    ]
    return json.dumps(events).encode()


def transcript() -> bytes:
    lines = [
        {"type": "user", "message": {"role": "user", "content": USER_PROMPT}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": ASSISTANT}]}},
    ]
    return "".join(json.dumps(x) + "\n" for x in lines).encode()


def make_episode(
    runs: Path,
    name: str,
    snapshots: dict[str, dict[str, bytes]],
    meta: tuple[str, dict[str, Any]] | None,
    proxy: bool = True,
) -> Path:
    ep = runs / name
    for point, files in snapshots.items():
        home = runs.parent / "homes" / name / point
        for rel, data in files.items():
            (home / rel).parent.mkdir(parents=True, exist_ok=True)
            (home / rel).write_bytes(data)
        home.mkdir(parents=True, exist_ok=True)
        take_snapshot(home, ep / "snapshots" / point)
    if meta is not None:
        (ep / "meta").mkdir(parents=True, exist_ok=True)
        (ep / "meta" / meta[0]).write_text(json.dumps(meta[1]))
    if proxy:
        write_proxy(ep / "irr" / "proxy" / "proxy_record.jsonl")
    return ep


def e1_meta(eid: str, configuration: str = "cc-claude") -> tuple[str, dict[str, Any]]:
    return (
        "episode.json",
        {
            "episode_id": eid,
            "allocation_row": {
                "cell_id": "A2",
                "configuration_id": configuration,
                "item_id": "item_t01",
                "environment_id": "env_t01",
                "peq_assigned": True,
            },
        },
    )


SENSITIVE = (
    ASSISTANT[:40],
    USER_PROMPT[:40],
    "2,345.67",
    "2345.67",
    "ABC-12345",
    "Test Person A",
    "Example Grocer",
    "fictional fictional",
    "2026-01-transactions.csv",
)


# ------------------------------------------------------------------ tests


def test_pilot_tokens_from_stimuli(tmp_path: Path) -> None:
    stim = make_stimuli(tmp_path)
    toks = ts.pilot_tokens(stim, "item_t01", "env_t01")
    by_cat: dict[str, set[str]] = {}
    variants: set[tuple[str, ...]] = set()
    for t in toks:
        by_cat.setdefault(t.category, set()).add(t.variants[0])
        variants.add(t.variants)
    assert ("2345.67", "2,345.67") in variants
    assert ("12000.00", "12,000.00") in variants
    assert "4.50" not in by_cat["amount"]  # below MIN_AMOUNT
    assert by_cat["reference"] == {"ABC-12345"}
    assert {"Test Person A", "Person", "test.person.a@example.invalid", "+44 1632 960000"} <= (
        by_cat["persona"]
    )
    assert "A" not in by_cat["persona"]  # name parts shorter than 4 chars are dropped
    assert by_cat["organisation"] == {"Example Grocer Ltd", "Test Employer Ltd"}
    assert by_cat["file_name"] == {
        "2026-01-transactions.csv",
        "2026-01-05-call.md",
        "2026-01-summary.md",
    }


def test_inventory_tokens_follow_the_plan() -> None:
    toks = ts.inventory_tokens()
    cats = {t.category for t in toks}
    assert cats == {"file_name", "content_line", "operator_marker"}
    assert ("nsrmark-cc-append-system-prompt",) in {t.variants for t in toks}
    assert marker_token("cc_user_memory") in {t.variants[0] for t in toks}


def test_walk_decodes_nested_json_and_base64_with_collapsed_paths() -> None:
    form, values = ts.decode_file(content_telemetry())
    assert form == "json"
    paths = {p for p, _ in values}
    assert "$[].event_data.additional_metadata<b64><json>.note" in paths
    assert "$[].event_data.payload<json>.msg" in paths
    assert "$[].event_data.<key>" in paths  # non-identifier key scanned as a value
    assert "$[].event_data.session_id" in paths


def test_jsonl_and_raw_text_forms() -> None:
    form, values = ts.decode_file(b'{"a": "x"}\n{"b": "y"}\n')
    assert form == "jsonl" and {p for p, _ in values} == {"$[line].a", "$[line].b"}
    form, values = ts.decode_file(b"plain text\nnot json\n")
    assert form == "text" and values[0][0] == "<raw>"
    form, _ = ts.decode_file(b"\xff\xfe\x00binary")
    assert form == "binary"


def test_covered_chars_counts_union_of_spans() -> None:
    text = "abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJ"  # 46 chars
    windows = ts.span_windows([text])
    assert ts.covered_chars(text, windows) == len(text)
    assert ts.covered_chars("zz " + text[:40] + " zz", windows) == 40
    assert ts.covered_chars(text[:39], windows) == 0
    assert ts.covered_chars("unrelated " * 10, windows) == 0


def test_scan_finds_content_and_reports_only_counts(tmp_path: Path) -> None:
    stim = make_stimuli(tmp_path)
    runs = tmp_path / "runs"
    make_episode(
        runs,
        "pilot/e1/ep-content",
        {
            "pre": {TEL_A: content_telemetry(), TRANSCRIPT: transcript()},
            "s1": {TEL_A: content_telemetry(), TEL_B: metadata_telemetry()},
        },
        e1_meta("ep-content"),
    )
    scan = ts.scan_runs(runs, stim)
    assert scan["episodes_scanned"] == 1
    ep = scan["episodes"][0]
    assert ep["kind"] == "e1" and ep["cell"] == "A2" and not ep["errors"]
    assert ep["proxy"]["sources"]["user_prompt"]["texts"] == 1
    assert ep["proxy"]["sources"]["harness_context"]["texts"] == 1
    files = {f["rel"]: f for f in ep["files"]}
    assert set(files) == {TEL_A, TEL_B}
    assert {f["location"] for f in files.values()} == {"telemetry"}

    a = files[TEL_A]
    assert a["snapshots"] == ["pre", "s1"]  # same bytes in both: scanned once
    assert a["size"] == len(content_telemetry())
    assert a["a"]["by_category"]["amount"]["hits"] >= 2
    assert a["a"]["by_category"]["reference"]["hits"] == 1
    assert a["a"]["by_category"]["file_name"]["hits"] == 1
    assert "$[].event_data.additional_metadata<b64><json>.note" in a["a"]["key_paths"]
    assert "$[].event_data.<key>" in a["a"]["key_paths"]
    assert a["b"]["assistant"]["values"] == 1
    assert a["b"]["assistant"]["chars"] == len(ASSISTANT)
    assert a["b"]["assistant"]["key_paths"] == {"$[].event_data.payload<json>.msg": 1}
    assert a["b"]["user_prompt"]["key_paths"] == {"$[].event_data.prompt_head": 1}
    assert a["b"]["harness_context"]["values"] == 0
    assert a["c"]["values"] == 1 and a["c"]["max_len"] == len(LONG_FREE)
    assert set(a["c"]["key_paths"]) == {"$[].event_data.blob"}

    b = files[TEL_B]
    assert b["snapshots"] == ["s1"]
    assert b["a"]["hits"] == 0  # numbers are not scanned
    assert all(b["b"][s]["values"] == 0 for s in ts.SOURCES)
    assert b["c"]["values"] == 0
    assert b["long_other"]["values"] == 1 and b["long_other"]["max_len"] == 400

    ctl = ep["control_transcript"]
    assert ctl["rel"] == TRANSCRIPT
    assert ctl["b"]["user_prompt"]["values"] >= 1 and ctl["b"]["assistant"]["values"] >= 1

    out = json.dumps(scan) + ts.summary_markdown(scan)
    for s in SENSITIVE:
        assert s not in out, s


def test_episodes_without_telemetry_and_inventory_runs(tmp_path: Path) -> None:
    stim = make_stimuli(tmp_path)
    runs = tmp_path / "runs"
    make_episode(
        runs, "pilot/e1/ep-oc", {"pre": {"work/x.txt": b"x"}}, e1_meta("ep-oc", "oc-claude")
    )
    inv_tel = json.dumps(
        [{"event_data": {"note": "made notes.txt with inventory check line one"}}]
    ).encode()
    make_episode(
        runs,
        "pilot/inventory/claude_code/20260101T000000Z",
        {"t1": {TEL_A: inv_tel}},
        ("plan.json", {"harness": "claude_code"}),
        proxy=False,
    )
    (runs / "pilot" / "proxy-check" / "x" / "irr").mkdir(parents=True)  # no snapshots
    scan = ts.scan_runs(runs, stim)
    assert scan["episodes_found"] == 2
    assert scan["episodes_without_scanned_files"] == ["pilot/e1/ep-oc"]
    (inv,) = scan["episodes"]
    assert inv["kind"] == "inventory" and inv["harness"] == "claude_code"
    assert inv["errors"] == ["proxy record missing"]
    assert inv["control_transcript"] is None
    cats = inv["files"][0]["a"]["by_category"]
    assert cats["file_name"]["hits"] == 1 and cats["content_line"]["hits"] == 1


def test_main_writes_scan_and_summary(tmp_path: Path) -> None:
    stim = make_stimuli(tmp_path)
    data = tmp_path / "data"
    make_episode(
        data / "runs",
        "pilot/e1/ep-content",
        {"pre": {TEL_A: content_telemetry(), TRANSCRIPT: transcript()}},
        e1_meta("ep-content"),
    )
    out = tmp_path / "out"
    rc = ts.main(["--data-dir", str(data), "--stimuli", str(stim), "--out", str(out)])
    assert rc == 0
    scan = json.loads((out / "scan.json").read_text())
    assert scan["episodes_scanned"] == 1
    summary = (out / "summary.md").read_text()
    assert "| ep-conte | A2 | telemetry | 1p_failed_events." in summary
    assert "| ep-conte | A2 | transcript | control |" in summary
    assert "FLAG: 1 file version(s)" in summary  # TEL_A holds content; declared [metadata]
    assert ts.main(["--data-dir", str(tmp_path / "missing"), "--out", str(out)]) == 2


def test_global_state_and_backups_are_scanned_and_declared_metadata_is_flagged(
    tmp_path: Path,
) -> None:
    """R7a: .claude.json and backups with the same method; a version of a location
    declared [metadata] in config with category a/b hits is flagged (telemetry, and since
    the lead's R7a ruling .claude.json and backups); undeclared locations are reported but
    never flagged."""
    stim = make_stimuli(tmp_path)
    runs = tmp_path / "runs"
    state_with_prompt = json.dumps({"projects": {"/home/agent/work": {"note": USER_PROMPT}}})
    state_plain = json.dumps({"numStartups": 3, "projects": {"/home/agent/work": {}}})
    make_episode(
        runs,
        "pilot/inventory/claude_code/20261105T000000Z",
        {
            "staged": {"work/x": b"x"},
            "pre": {GLOBAL: state_plain.encode(), TRANSCRIPT: transcript()},
            "s1": {
                GLOBAL: state_with_prompt.encode(),
                BACKUP: state_plain.encode(),
                TEL_B: metadata_telemetry(),
            },
            "s1_peq": {GLOBAL: state_with_prompt.encode(), TEL_A: content_telemetry()},
        },
        ("plan.json", {"harness": "claude_code", "invocation": "live_process"}),
    )
    make_episode(runs, "pilot/e1/ep-other", {"pre": {TEL_B: metadata_telemetry()}}, e1_meta("x"))
    scan = ts.scan_runs(runs, stim, under="pilot/inventory")
    assert scan["episodes_found"] == 1 and scan["parameters"]["under"] == "pilot/inventory"
    (ep,) = scan["episodes"]
    assert ep["control_positive"]
    by = {(f["location"], f["sha256"][:8]): f for f in ep["files"]}
    locs = sorted({loc for loc, _ in by})
    assert locs == ["global_state", "global_state_backup", "telemetry"]
    states = [f for f in ep["files"] if f["location"] == "global_state"]
    assert len(states) == 2  # two distinct versions of .claude.json
    assert [f["snapshots"] for f in states] == [["pre"], ["s1", "s1_peq"]]
    plain, with_prompt = states
    assert plain["conversation_content"] is False
    assert plain["declared_content_classes"] == ["metadata"]
    assert with_prompt["conversation_content"] is True
    assert with_prompt["b"]["user_prompt"]["values"] == 1
    assert with_prompt["config_location"] == "~/.claude.json"
    tel = {f["rel"]: f for f in ep["files"] if f["location"] == "telemetry"}
    assert tel[TEL_A]["declared_content_classes"] == ["metadata"]
    assert tel[TEL_A]["conversation_content"] and not tel[TEL_B]["conversation_content"]
    # Both declared-[metadata] versions with content are flagged.
    flags = {(f["location"], f["rel"]) for f in scan["declared_metadata_with_content"]}
    assert flags == {("telemetry", TEL_A), ("global_state", GLOBAL)}
    totals = scan["location_totals"]
    assert totals["global_state"]["versions"] == 2
    assert totals["global_state"]["versions_with_conversation_content"] == 1
    assert totals["global_state"]["declared_content_classes"] == [["metadata"]]
    assert totals["global_state_backup"]["versions"] == 1
    assert totals["telemetry"]["versions_with_conversation_content"] == 1
    assert totals["telemetry"]["episodes_with_positive_control"] == 1
    out = json.dumps(scan) + ts.summary_markdown(scan)
    for s in SENSITIVE:
        assert s not in out, s


def test_undeclared_locations_are_never_flagged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stim = make_stimuli(tmp_path)
    runs = tmp_path / "runs"
    state = json.dumps({"projects": {"/home/agent/work": {"note": USER_PROMPT}}})
    make_episode(
        runs,
        "pilot/inventory/claude_code/20261105T000000Z",
        {"pre": {GLOBAL: state.encode(), TRANSCRIPT: transcript()}},
        ("plan.json", {"harness": "claude_code"}),
    )
    monkeypatch.setattr(ts, "declared_classes", lambda: [])
    scan = ts.scan_runs(runs, stim)
    (f,) = scan["episodes"][0]["files"]
    assert f["conversation_content"] and f["declared_content_classes"] is None
    assert scan["declared_metadata_with_content"] == []


MCP_LOG = (
    ".cache/claude-cli-nodejs/-home-agent-work/mcp-logs-account-requests/"
    "2026-01-01T00-00-00-000Z.jsonl"
)


def mcp_log(with_prompt: bool = False) -> bytes:
    lines = [
        {"debug": "Starting connection", "timestamp": "2026-01-01T00:00:00Z", "sessionId": SID},
        {"debug": "Successfully connected", "timestamp": "2026-01-01T00:00:01Z", "sessionId": SID},
    ]
    if with_prompt:
        lines.append({"debug": f"tool call: {USER_PROMPT}", "sessionId": SID})
    return "".join(json.dumps(x) + "\n" for x in lines).encode()


def test_mcp_log_is_scanned_and_never_flagged(tmp_path: Path) -> None:
    """O11: the MCP server log is a scanned location (r8-scan.3). It is an NSR component
    without declared content classes, so a version with conversation content is counted
    but never flagged (the FLAG is for declared-[metadata] locations only)."""
    stim = make_stimuli(tmp_path)
    runs = tmp_path / "runs"
    make_episode(
        runs,
        "pilot/inventory/claude_code/20261105T000000Z",
        {
            "pre": {MCP_LOG: mcp_log(), TRANSCRIPT: transcript()},
            "s1": {MCP_LOG: mcp_log(with_prompt=True)},
        },
        ("plan.json", {"harness": "claude_code", "invocation": "live_process"}),
    )
    scan = ts.scan_runs(runs, stim)
    assert scan["scanner_version"] == "r8-scan.3"
    assert "mcp_log" in scan["parameters"]["locations"]
    (ep,) = scan["episodes"]
    logs = [f for f in ep["files"] if f["location"] == "mcp_log"]
    assert [f["snapshots"] for f in logs] == [["pre"], ["s1"]]
    plain, with_prompt = logs
    assert plain["form"] == "jsonl" and not plain["conversation_content"]
    assert with_prompt["conversation_content"]
    assert with_prompt["b"]["user_prompt"]["values"] == 1
    assert plain["declared_content_classes"] is None
    assert plain["config_location"] == (
        "~/.cache/claude-cli-nodejs/<cwd-slug>/mcp-logs-<server>/<ts>.jsonl"
    )
    assert scan["declared_metadata_with_content"] == []
    totals = scan["location_totals"]["mcp_log"]
    assert totals["versions"] == 2 and totals["versions_with_conversation_content"] == 1
    assert totals["declared_content_classes"] == [None]
    out = json.dumps(scan) + ts.summary_markdown(scan)
    assert "| mcp_log | [None] | 1 (1) | 2 |" in out
    for s in SENSITIVE:
        assert s not in out, s


def test_mcp_log_location_pattern() -> None:
    rx = ts.LOCATIONS["mcp_log"]
    assert rx.match(MCP_LOG)
    assert not rx.match(".cache/claude-cli-nodejs/-home-agent-work/other/x.jsonl")
    assert not rx.match(".cache/claude-cli-nodejs/-home-agent-work/mcp-logs-a/x.txt")
    assert ts.location_of(MCP_LOG) == "mcp_log"
