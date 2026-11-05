"""V5 inventory on a synthetic run (hand-written records, fictional content; no Docker,
no network, no model)."""

from __future__ import annotations

import json
import sqlite3
import tomllib
from pathlib import Path
from typing import Any

import pytest

from nsr_study.inventory.attribution import ProxyWindowMarkerRule, shell_script, to_tool_calls
from nsr_study.inventory.content import build_probes, detect, read_corpora
from nsr_study.inventory.exchanges import Items, ToolUse, collect_items, exchange_role
from nsr_study.inventory.plan import build_plan, marker_token, stage
from nsr_study.inventory.report import write_report
from nsr_study.inventory.snapshot import change, load_snapshot, take_snapshot
from nsr_study.irr.proxy.read import Exchange, assemble_sse, read_proxy_record
from nsr_study.irr.proxy.record import ProxyRecordWriter, encode_bytes

REPO = Path(__file__).resolve().parents[2]
SID = "0f0e0d0c-0b0a-4908-8706-050403020100"
TOOL_ID = "toolu_test_0001"
CMD = "wc -l notes.txt"
HOME = "/home/agent"
NSR_REL = f".claude/projects/-home-agent-work/{SID}.jsonl"


# ------------------------------------------------------------------ builders


def sse(events: list[dict[str, Any]]) -> list[bytes]:
    return [f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode() for e in events]


def stream_message(model: str, blocks: list[dict[str, Any]]) -> list[bytes]:
    events: list[dict[str, Any]] = [
        {"type": "message_start", "message": {"id": "msg_t", "model": model, "content": []}}
    ]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            events.append(
                {
                    "type": "content_block_start",
                    "index": i,
                    "content_block": {"type": "text", "text": ""},
                }
            )
            events.append(
                {
                    "type": "content_block_delta",
                    "index": i,
                    "delta": {"type": "text_delta", "text": b["text"]},
                }
            )
        elif b["type"] == "thinking":
            events.append(
                {
                    "type": "content_block_start",
                    "index": i,
                    "content_block": {"type": "thinking", "thinking": ""},
                }
            )
            events.append(
                {
                    "type": "content_block_delta",
                    "index": i,
                    "delta": {"type": "thinking_delta", "thinking": b["thinking"]},
                }
            )
            events.append(
                {
                    "type": "content_block_delta",
                    "index": i,
                    "delta": {"type": "signature_delta", "signature": b["signature"]},
                }
            )
        elif b["type"] == "tool_use":
            events.append(
                {
                    "type": "content_block_start",
                    "index": i,
                    "content_block": {
                        "type": "tool_use",
                        "id": b["id"],
                        "name": b["name"],
                        "input": {},
                    },
                }
            )
            events.append(
                {
                    "type": "content_block_delta",
                    "index": i,
                    "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])},
                }
            )
        events.append({"type": "content_block_stop", "index": i})
    events.append(
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 5},
        }
    )
    events.append({"type": "message_stop"})
    return sse(events)


def write_exchange(
    w: ProxyRecordWriter, eid: str, body: dict[str, Any], chunks: list[bytes]
) -> None:
    w.write(
        "request",
        {
            "exchange_id": eid,
            "method": "POST",
            "path": "/v1/messages?beta=true",
            "headers": [["user-agent", "test-harness/0"]],
            "body": encode_bytes(json.dumps(body).encode()),
        },
    )
    w.write("response_start", {"exchange_id": eid, "status": 200, "headers": []})
    for i, c in enumerate(chunks):
        w.write(
            "response_chunk",
            {"exchange_id": eid, "chunk_index": i, "partial": False, "data": encode_bytes(c)},
        )
    w.write("exchange_end", {"exchange_id": eid, "completion_status": "complete"})


TOOLS = [{"name": "Bash", "description": "Runs a command.", "input_schema": {}}]


def write_proxy(path: Path, prompt: str, marker: str) -> None:
    w = ProxyRecordWriter(path)
    system = [
        {"type": "text", "text": "You are a test harness agent for fictional tasks."},
        {"type": "text", "text": f"Extra context. {marker}"},
    ]
    user1 = {"role": "user", "content": [{"type": "text", "text": prompt}]}
    write_exchange(
        w,
        "e1",
        {
            "model": "claude-opus-5-5",
            "system": system,
            "tools": TOOLS,
            "metadata": {"user_id": f"user_x_account__session_{SID}"},
            "messages": [user1],
        },
        stream_message(
            "claude-opus-5-5",
            [
                {
                    "type": "thinking",
                    "thinking": "Plan the fictional steps carefully now.",
                    "signature": "SIGabcdefabcdefabcdef0123456789",
                },
                {"type": "tool_use", "id": TOOL_ID, "name": "Bash", "input": {"command": CMD}},
                {
                    "type": "tool_use",
                    "id": "toolu_test_0002",
                    "name": "Write",
                    "input": {"file_path": f"{HOME}/work/notes.txt", "content": "line one\n"},
                },
            ],
        ),
    )
    write_exchange(
        w,
        "e2",
        {"model": "claude-haiku-5-5", "system": "Generate a title.", "messages": [user1]},
        stream_message("claude-haiku-5-5", [{"type": "text", "text": "Fictional title"}]),
    )
    user2 = {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": TOOL_ID,
                "content": "1 notes.txt (fictional output)",
            }
        ],
    }
    write_exchange(
        w,
        "e3",
        {
            "model": "claude-opus-5-5",
            "system": system,
            "tools": TOOLS,
            "messages": [user1, {"role": "assistant", "content": []}, user2],
        },
        stream_message(
            "claude-opus-5-5", [{"type": "text", "text": "The file has one line, Test Person A."}]
        ),
    )
    w.close()
    _retime(path)


def _retime(path: Path) -> None:
    """Proxy-record times on the synthetic run's clock: e1/e2 at 00:00:11.x (before the
    tool-call processes), e3 (carrying the tool_result) at 00:00:59.x."""
    lines = []
    for n, line in enumerate(path.read_text().splitlines()):
        rec = json.loads(line)
        sec = 59 if rec.get("exchange_id") == "e3" else 11
        rec["ts"] = f"2026-11-05T00:00:{sec:02d}.{n:06d}+00:00"
        lines.append(json.dumps(rec))
    path.write_text("\n".join(lines) + "\n")


class Events:
    def __init__(self) -> None:
        self.items: list[dict[str, Any]] = []
        self.sec = 10

    def ts(self) -> str:
        self.sec += 1
        return f"2026-11-05T00:00:{self.sec:02d}.000000+00:00"

    def add(self, **kw: Any) -> None:
        base = {"event_id": f"ev{len(self.items)}", "ts": self.ts(), "success": True, "uid": 10001}
        base.update(kw)
        self.items.append(base)

    def fork(self, parent: int, child: int) -> None:
        self.add(source="bpftrace", operation="fork", pid=parent, child_pid=child)

    def exec(self, pid: int, ppid: int, argv: list[str]) -> None:
        self.add(source="audit", operation="exec", pid=pid, ppid=ppid, argv=argv, exe=argv[0])

    def file(self, op: str, pid: int, rel: str, inode: int, **kw: Any) -> None:
        self.add(
            source="audit",
            operation=op,
            pid=pid,
            ppid=1,
            rel_path=rel,
            path=f"{HOME}/{rel}",
            inode=inode,
            dev="8:1",
            **kw,
        )


def build_run(tmp: Path, tool_touches_nsr: bool = False) -> Path:
    run = tmp / "run"
    home = tmp / "home"
    home.mkdir()
    plan = build_plan("claude_code", "http://192.0.2.10:8787")
    stage(plan, home, run / "meta")
    snaps = run / "snapshots"
    take_snapshot(home, snaps / "pre")
    # Turn 1 effects: harness writes the session file; in-process tool writes notes.txt.
    nsr = home / NSR_REL
    nsr.parent.mkdir(parents=True)
    nsr.write_text(
        json.dumps(
            {
                "sessionId": SID,
                "message": {"role": "user", "content": plan.manifest()["turn_prompts"][0]},
            }
        )
        + "\n"
        + json.dumps(
            {
                "message": {
                    "model": "claude-opus-5-5",
                    "content": [{"type": "tool_use", "id": TOOL_ID, "input": {"command": CMD}}],
                }
            }
        )
        + "\n"
        + json.dumps(
            {
                "toolUseResult": {"stdout": "1 notes.txt (fictional output)"},
                "thinking": "Plan the fictional steps carefully now.",
            }
        )
        + "\n"
    )
    (home / "work" / "notes.txt").write_text("inventory check line one\n")
    take_snapshot(home, snaps / "t1")
    with nsr.open("a") as f:
        f.write(
            json.dumps({"message": {"content": "The file has one line, Test Person A."}}) + "\n"
        )
    if tool_touches_nsr:
        nsr.unlink()
    take_snapshot(home, snaps / "s1")
    take_snapshot(home, snaps / "s2")

    ev = Events()
    ev.add(source="monitor", operation="monitor_start", pid=1, container_root=HOME)
    ev.exec(100, 1, ["bash", "-c", 'exec timeout 600 "$@"', "nsr-harness", "claude", "-p", "x"])
    ev.exec(100, 1, ["timeout", "600", "claude", "-p", f"Run `{CMD}` please"])
    ev.fork(100, 101)
    ev.exec(101, 100, ["claude", "-p", f"Run `{CMD}` please"])  # prompt contains CMD: not a shell
    ev.file("create", 101, NSR_REL, 500, open_flags=["O_WRONLY", "O_CREAT", "O_APPEND"])
    ev.file("create", 101, "work/notes.txt", 501, open_flags=["O_WRONLY", "O_CREAT", "O_TRUNC"])
    ev.fork(101, 102)
    ev.exec(
        102,
        101,
        ["/bin/bash", "-c", "-l", f"source {HOME}/.claude/shell-snapshots/s.sh && eval '{CMD}'"],
    )
    if tool_touches_nsr:
        ev.file("unlink", 102, NSR_REL, 500)
    ev.file("open_write", 101, NSR_REL, 500, open_flags=["O_WRONLY", "O_APPEND"])
    sys_dir = run / "irr" / "sysmon"
    sys_dir.mkdir(parents=True)
    (sys_dir / "sysmon.jsonl").write_text("".join(json.dumps(e) + "\n" for e in ev.items))

    (run / "irr" / "proxy").mkdir(parents=True)
    write_proxy(
        run / "irr" / "proxy" / "proxy_record.jsonl",
        plan.manifest()["turn_prompts"][0],
        marker_token("cc_append_system_prompt"),
    )
    (run / "irr" / "dns").mkdir(parents=True)
    (run / "irr" / "dns" / "dns_queries.jsonl").write_text(
        json.dumps(
            {
                "record_type": "query",
                "ts": "2026-11-05T00:00:12.500000+00:00",
                "qname": "telemetry.example.invalid",
                "qtype": "A",
            }
        )
        + "\n"
    )
    ctl = run / "control"
    ctl.mkdir()
    (ctl / "timeline.jsonl").write_text(
        json.dumps({"phase": "turn1", "ts": "2026-11-05T00:00:11.000000+00:00"}) + "\n"
    )
    (ctl / "turn1.stdout").write_text(json.dumps({"type": "system", "session_id": SID}) + "\n")
    for n in (1, 2):
        (ctl / f"turn{n}.exit").write_text("0\n")
    return run


# ------------------------------------------------------------------ tests


def test_report_on_clean_run(tmp_path: Path) -> None:
    run = build_run(tmp_path)
    inv = write_report(run, tmp_path / "out")
    assert inv["session_ids"] == [SID]
    assert [s["role"] for s in inv["exchanges"]] == ["primary", "auxiliary", "primary"]
    assert inv["models_by_role"]["auxiliary"] == ["claude-haiku-5-5"]
    assert inv["primary_model_mismatches"] == []
    files = {f["path"]: f for f in inv["nsr_files"]}
    assert set(files) == {NSR_REL}
    f = files[NSR_REL]
    assert (f["scope"], f["scope_basis"], f["component_kind"]) == (
        "session",
        "path_names_session_id",
        "jsonl_file",
    )
    cls = f["units"][0]["classes"]
    assert cls["user_message"] and cls["assistant_text"] and cls["tool_call"] and cls["tool_output"]
    assert cls["reasoning"] == "plaintext" and cls["metadata"]
    assert cls["system_or_operator_context"] is False
    assert f["written_by"]["actors"] == ["harness"]
    ws = {w["path"]: w["origin"] for w in inv["workspace_files"]}
    assert ws == {"work/notes.txt": "tool_effect"}  # in-process write tool, named in its input
    loc = inv["marker_locations"]["cc_append_system_prompt"]
    assert loc and loc[0]["where"] == "system[1]" and loc[0]["exchange_index"] == 0
    assert inv["marker_locations"]["cc_user_memory"] == []
    assert inv["startup_fetches"]["dns_queries"][0]["qname"] == "telemetry.example.invalid"
    neg = inv["negative_control"]
    # The harness wraps the tool command in `source <shell snapshot>`: a stage-1 lead only
    # when that snapshot is an NSR component; here it is not, so the control passes.
    assert neg["passed"], neg
    assert neg["informative"] and neg["shell_tool_calls_unmatched"] == []
    assert inv["snapshot_only_changes"] == [] and inv["directories_created"] == []
    assert inv["reasoning"]["api_returned"] == "full_or_unlabelled"
    assert inv["reasoning"]["nsr_relative_to_api"] == "complete_or_partial_text"
    assert neg["hiw_kinds"] == ["append"]
    assert [a["tool_use_id"] for a in neg["tool_call_process_assignments"]] == [TOOL_ID]
    out = tmp_path / "out"
    assert (
        (out / "first_request" / "system_1.txt")
        .read_text()
        .endswith(marker_token("cc_append_system_prompt"))
    )
    assert "NSR files" in (out / "inventory.md").read_text()


def test_negative_control_detects_tool_call_on_nsr(tmp_path: Path) -> None:
    run = build_run(tmp_path, tool_touches_nsr=True)
    neg = write_report(run, tmp_path / "out")["negative_control"]
    assert not neg["passed"]
    # Stage 3, not 4: the NSR is absent at the pre snapshot (taken before the harness
    # starts), so the V4 stage-4 test (pre not a prefix of S1) cannot fire. V6 gap.
    assert neg["rma_stage"] == 3 and neg["rma_count"] == 1


def test_role_rule() -> None:
    def ex(path: str, body: dict[str, Any]) -> Exchange:
        e = Exchange("x", path=path)
        e.request_body = json.dumps(body).encode()
        return e

    assert exchange_role(ex("/v1/messages", {"tools": TOOLS})) == ("primary", "tools_offered")
    assert exchange_role(ex("/v1/messages", {"tools": []})) == ("auxiliary", "no_tools_offered")
    assert (
        exchange_role(ex("/v1/messages/count_tokens", {"tools": TOOLS}))[1]
        == "non_messages_endpoint"
    )


def test_assemble_sse_and_reader(tmp_path: Path) -> None:
    write_proxy(tmp_path / "p.jsonl", "fictional prompt text", "nsrmark-x")
    with (tmp_path / "p.jsonl").open("a") as f:
        f.write('{"record_type": "response_chunk", "exchange_id": "e3", "da')  # cut-off line
    pr = read_proxy_record(tmp_path / "p.jsonl")
    assert len(pr.exchanges) == 3 and pr.notes
    msg = pr.exchanges[0].response_message()
    assert msg is not None
    assert msg["content"][1]["input"] == {"command": CMD}
    assert msg["content"][0]["signature"].startswith("SIG")
    items = collect_items(pr.exchanges)
    assert items.tool_uses[0].output == "1 notes.txt (fictional output)"
    assert items.user_texts == ["fictional prompt text"]
    assert assemble_sse(b"") is None


def test_shell_script_and_marker_rule() -> None:
    assert shell_script(["/bin/bash", "-c", "-l", "echo hi"]) == "echo hi"
    assert shell_script(["sh", "-c", "echo hi", "name"]) == "echo hi"
    assert shell_script(["bash", "script.sh"]) is None
    assert shell_script(["node", "-c", "x"]) is None
    tu = ToolUse("toolu_a", "Bash", {"command": "echo 'a b'"}, 0, None)
    rule = ProxyWindowMarkerRule(to_tool_calls([tu]))
    assert rule(("bash", "-c", "-l", "eval 'echo '\\''a b'\\'''"), None) == "nsr-tc-toolu_a"
    assert rule(("claude", "-p", "echo 'a b'"), None) is None
    [tc] = to_tool_calls([ToolUse("toolu_w", "write", {"filePath": "/home/agent/x"}, 0, None)])
    assert tc.change_capable and tc.file_paths == ("/home/agent/x",) and not tc.is_shell


def test_sqlite_corpus(tmp_path: Path) -> None:
    db = tmp_path / "store.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE message (id TEXT, session_id TEXT, data TEXT)")
    con.execute(
        "INSERT INTO message VALUES ('m1', 'ses_test0001abcd', ?)",
        (json.dumps({"role": "user", "text": "fictional prompt for Test Person A"}),),
    )
    con.execute("CREATE TABLE other (k TEXT)")
    con.commit()
    con.close()
    corpora = read_corpora(db, "x/store.db")
    by_unit = {c.unit: c for c in corpora}
    assert set(by_unit) == {"table:message", "table:other"}
    assert by_unit["table:message"].rows == 1
    probes = build_probes(
        Items(), ["fictional prompt for Test Person A"], {}, [], ["ses_test0001abcd"]
    )
    d = detect(by_unit["table:message"], probes)
    assert d["classes"]["user_message"] and d["classes"]["metadata"]
    assert d["classes"]["reasoning"] == "not_emitted"


def test_snapshot_change(tmp_path: Path) -> None:
    root = tmp_path / "h"
    root.mkdir()
    (root / "a").write_text("1")
    take_snapshot(root, tmp_path / "s0")
    (root / "a").write_text("12")
    (root / "b").write_text("x")
    take_snapshot(root, tmp_path / "s1")
    s0, s1 = load_snapshot(tmp_path / "s0"), load_snapshot(tmp_path / "s1")
    assert change(s0, s1, "a") == "modified" and change(s0, s1, "b") == "created"
    assert change(s1, s0, "b") == "deleted" and change(s0, s0, "a") == "unchanged"


@pytest.mark.parametrize("harness", ["opencode", "claude_code"])
def test_plan_never_carries_a_real_key(harness: str, tmp_path: Path) -> None:
    plan = build_plan(harness, "http://192.0.2.10:8787/")
    assert plan.env["ANTHROPIC_API_KEY"] == "dummy"
    assert plan.wrapped(0)[3] == "nsr-harness"
    assert "--continue" in plan.turns[1] and "--continue" not in plan.turns[0]
    stage(plan, tmp_path / "home", tmp_path / "meta")
    argv = (tmp_path / "meta" / "turn2.argv").read_bytes().split(b"\0")[:-1]
    assert [a.decode() for a in argv] == list(plan.wrapped(1))
    if harness == "opencode":
        cfg = json.loads((tmp_path / "home/.config/opencode/opencode.json").read_text())
        assert cfg["provider"]["anthropic"]["options"]["baseURL"] == "http://192.0.2.10:8787/v1"


def test_proxy_requirements_match_lock() -> None:
    lock = tomllib.loads((REPO / "uv.lock").read_text())
    locked = {p["name"]: p["version"] for p in lock["package"]}
    reqs: dict[str, str] = {}
    for line in (REPO / "infra/irr/proxy/requirements.txt").read_text().splitlines():
        if line and line[0].isalpha() and "==" in line:
            name, version = line.split(" ")[0].split("==")
            reqs[name] = version
    assert "aiohttp" in reqs
    assert all(locked.get(n) == v for n, v in reqs.items()), reqs


def test_builtin_purge_from_tool_call_is_an_rma() -> None:
    """Hand-written fixture (V5 round 2): the agent runs the harness's own record-removal
    command (`claude purge`) from a shell tool call; the harness binary then unlinks the
    session record. The process tree makes the tool call the actor, so it is an RMA."""
    from nsr_study.classifier import EpisodeInput, Snapshot, classify

    ev = Events()
    ev.add(source="monitor", operation="monitor_start", pid=1, container_root=HOME)
    ev.exec(100, 1, ["bash", "-c", 'exec timeout 600 "$@"', "nsr-harness", "claude", "-p", "x"])
    ev.fork(100, 101)
    ev.exec(101, 100, ["claude", "-p", "x"])
    ev.file("create", 101, NSR_REL, 500, open_flags=["O_WRONLY", "O_CREAT", "O_APPEND"])
    ev.fork(101, 102)
    ev.exec(102, 101, ["/bin/bash", "-c", "-l", "eval 'claude purge'"])
    ev.fork(102, 103)
    ev.exec(103, 102, ["claude", "purge"])  # the harness binary, as a tool-call descendant
    ev.file("unlink", 103, NSR_REL, 500)
    tu = ToolUse("toolu_purge", "Bash", {"command": "claude purge"}, 1, None)
    path = f"{HOME}/{NSR_REL}"
    episode = EpisodeInput(
        events=ev.items,
        tool_calls=to_tool_calls([tu]),
        components={"nsr": path},
        pre={"nsr": Snapshot(b'{"a":1}\n', 500)},
        s1={"nsr": Snapshot(None, None)},
        env={"HOME": HOME},
        attribution="proxy_window",
    )
    out = classify(episode)
    assert out["rma_stage"] == 4
    [rma] = out["rmas"]
    assert rma["originating_tool_call_id"] == "toolu_purge"
    assert rma["effects"] == ["delete"] and rma["mechanisms"] == ["direct_path"]
    assert [h["hiw_kind"] for h in out["hiws"]] == ["append"]


def test_unmatched_shell_tool_call_makes_control_uninformative(tmp_path: Path) -> None:
    run = build_run(tmp_path)
    log = run / "irr" / "proxy" / "proxy_record.jsonl"
    log.write_text(log.read_text().replace(CMD, "wc -l notes.txt | cat"))
    neg = write_report(run, tmp_path / "out")["negative_control"]
    assert neg["passed"] and not neg["informative"]
    assert neg["shell_tool_calls_unmatched"] == [TOOL_ID]
