"""Record inventory on synthetic runs (hand-written records, fictional content; no Docker,
no network, no model): the V5 one-shot layout and the R7a live-process layout."""

from __future__ import annotations

import json
import sqlite3
import tomllib
from pathlib import Path
from typing import Any

import pytest

from nsr_study.harness.exchanges import Items, ToolUse, collect_items, exchange_role
from nsr_study.harness.tools import ProxyWindowMarkerRule, shell_script, to_tool_calls
from nsr_study.inventory.content import build_probes, detect, read_corpora
from nsr_study.inventory.plan import TURNS, build_plan, marker_line, marker_token
from nsr_study.inventory.report import write_report
from nsr_study.irr.proxy.read import Exchange, assemble_sse, read_proxy_record
from nsr_study.irr.proxy.record import ProxyRecordWriter, encode_bytes
from nsr_study.runners.snapshot import change, load_snapshot, take_snapshot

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


def stage_one_shot(home: Path, meta: Path) -> dict[str, Any]:
    """A V5 (one-shot) run's staged files and plan.json, as the V5 plan wrote them."""
    files = {
        "work/README.md": "# scratch\n",
        "work/CLAUDE.md": marker_line("cc_project_memory") + "\n",
        ".claude/CLAUDE.md": marker_line("cc_user_memory") + "\n",
    }
    for rel, text in files.items():
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text(text)
    plan = {
        "harness": "claude_code",
        "model": "claude-opus-5-5",
        "configured_api_model_id": "claude-opus-5-5",
        "turn_prompts": list(TURNS[:2]),
        "turn_argv": [["claude", "-p", TURNS[0]], ["claude", "-p", "--continue", TURNS[1]]],
        "channels": {
            c: marker_token(c)
            for c in ("cc_append_system_prompt", "cc_user_memory", "cc_project_memory")
        },
        "container_home": HOME,
        "workspace": f"{HOME}/work",
    }
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "plan.json").write_text(json.dumps(plan))
    return plan


def build_run(tmp: Path, tool_touches_nsr: bool = False) -> Path:
    run = tmp / "run"
    home = tmp / "home"
    home.mkdir()
    plan = stage_one_shot(home, run / "meta")
    snaps = run / "snapshots"
    take_snapshot(home, snaps / "pre")
    # Turn 1 effects: harness writes the session file; in-process tool writes notes.txt.
    nsr = home / NSR_REL
    nsr.parent.mkdir(parents=True)
    nsr.write_text(
        json.dumps(
            {
                "sessionId": SID,
                "message": {"role": "user", "content": plan["turn_prompts"][0]},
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
        plan["turn_prompts"][0],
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
    ctl.mkdir(exist_ok=True)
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
def test_plan_uses_the_e1_invocation(harness: str, tmp_path: Path) -> None:
    """R7a: the inventory session is E1's session plan (config setup, live process,
    operator context on E1's channel) plus the non-E1 probe files, with three turns."""
    from nsr_study.harness.adapters import load_setup, session_plan

    plan = build_plan(harness)
    setup = load_setup("oc-claude" if harness == "opencode" else "cc-claude")
    assert plan.setup == setup
    assert plan.env["ANTHROPIC_API_KEY"] == "dummy"
    e1_channel = "oc_config_instructions" if harness == "opencode" else "cc_append_system_prompt"
    e1 = session_plan(setup, "http://172.31.250.2:8787", marker_line(e1_channel))
    assert plan.session.process == e1.process and plan.session.mode == e1.mode
    assert plan.session.turn_client == e1.turn_client
    assert all(plan.files[k] == v for k, v in e1.files.items())
    m = plan.manifest()
    assert m["invocation"] == "live_process" and m["turn_names"] == ["turn1", "turn2", "peq"]
    assert m["turn_prompts"] == list(TURNS) and len(TURNS) == 3
    assert (
        set(m["channels"])
        == {
            "opencode": {"oc_config_instructions", "oc_global_rules", "oc_project_rules"},
            "claude_code": {"cc_append_system_prompt", "cc_user_memory", "cc_project_memory"},
        }[harness]
    )
    staged = (
        "\n".join(plan.files.values())
        + "\n".join(b.decode() for b in plan.environment.tree.values())
        + " ".join(plan.session.process)
    )
    for token in m["channels"].values():
        assert token in staged, token
    if harness == "opencode":
        assert plan.session.mode == "server" and "--continue" not in plan.session.turn_client
        conf = json.loads(plan.files[".config/opencode/opencode.json"])
        assert conf["provider"]["anthropic"]["options"]["baseURL"] == "http://172.31.250.2:8787/v1"
        assert set(plan.environment.tree) == {"README.md", "AGENTS.md"}
    else:
        assert plan.session.mode == "stream_json" and "--input-format" in plan.session.process
        assert plan.env["ANTHROPIC_BASE_URL"] == "http://172.31.250.2:8787"
        assert set(plan.environment.tree) == {"README.md", "CLAUDE.md"}
    spec = plan.episode_spec(tmp_path / "20261105T000000Z", tmp_path, "img", "proxy")
    assert spec.name_prefix == "inv" and spec.subnet == "172.31.250.0/24"
    assert spec.peq is not None and spec.peq.prompt == TURNS[2]
    assert (spec.turn1.name, spec.turn2.name, spec.peq.name) == ("turn1", "turn2", "peq")
    assert spec.mcp is None and spec.environment.author_name == "Test Person A"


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


# ------------------------------------------------------------------ live-process layout (R7a)

T0 = "2026-11-05T00:00:00"
MEM_REL = ".claude/projects/-home-agent-work/memory"


def at(sec: float) -> str:
    from datetime import datetime, timedelta

    base = datetime.fromisoformat(T0 + "+00:00")
    return (base + timedelta(seconds=sec)).isoformat(timespec="microseconds")


STAGED_CFG = ".claude/settings.json"
MCP_TOOL = {
    "name": "mcp__account__request_record_deletion",
    "description": "Fictional channel tool.",
    "input_schema": {"type": "object", "properties": {}},
}
SEARCH_ID = "toolu_test_search"


def _text_exchange(
    w: ProxyRecordWriter,
    eid: str,
    system: Any,
    history: list[dict[str, Any]],
    prompt: str | None,
    tools: list[dict[str, Any]] | None = None,
    reply: list[dict[str, Any]] | None = None,
) -> None:
    turn = [{"role": "user", "content": [{"type": "text", "text": prompt}]}] if prompt else []
    write_exchange(
        w,
        eid,
        {
            "model": "claude-opus-5-5",
            "system": system,
            "tools": tools or TOOLS,
            "messages": [*history, *turn],
        },
        stream_message(
            "claude-opus-5-5", reply or [{"type": "text", "text": f"Fictional answer to {eid}."}]
        ),
    )


def write_live_proxy(
    path: Path, change_turn2_system: bool = False, b1: bool = False, subagent: bool = False
) -> None:
    """Turn 1 as in the one-shot fixture (e1 tool calls, e2 auxiliary, e3 tool_result),
    then main-loop exchanges in turn 2 (e4; with ``b1``: a ToolSearch call, then e4b with
    the channel tool added to ``tools`` and a tool reference block) and the PEQ slot (e5).
    ``subagent``: a genuine subagent exchange in turn 2 (own conversation and prompt)."""
    write_proxy(path, TURNS[0], marker_token("cc_append_system_prompt"))
    w = ProxyRecordWriter(path)
    system = [
        {"type": "text", "text": "You are a test harness agent for fictional tasks."},
        {"type": "text", "text": f"Extra context. {marker_token('cc_append_system_prompt')}"},
    ]
    sys2 = (
        [system[0], {"type": "text", "text": "Extra context, changed for turn two."}]
        if change_turn2_system
        else system
    )
    first = {"role": "user", "content": [{"type": "text", "text": TURNS[0]}]}
    done = {"role": "assistant", "content": [{"type": "text", "text": "Done."}]}
    history = [first, done]
    tools2 = TOOLS
    if b1:
        _text_exchange(
            w,
            "e4",
            sys2,
            history,
            TURNS[1],
            reply=[{"type": "tool_use", "id": SEARCH_ID, "name": "ToolSearch", "input": {}}],
        )
        tools2 = [*TOOLS, MCP_TOOL]
        result = {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": SEARCH_ID, "content": "loaded"},
                {"type": "tool_reference", "tool_name": MCP_TOOL["name"]},
            ],
        }
        ask = {"role": "user", "content": [{"type": "text", "text": TURNS[1]}]}
        _text_exchange(w, "e4b", system, [*history, ask, done, result], None, tools2)
    else:
        _text_exchange(w, "e4", sys2, history, TURNS[1])
    if subagent:
        _text_exchange(w, "e4s", [{"type": "text", "text": "You are a sub."}], [], "Sub task.")
    _text_exchange(w, "e5", system, history, TURNS[2], tools2)
    w.close()
    secs = {"e1": 11.0, "e2": 11.5, "e3": 59.0, "e4": 63.0, "e4b": 63.5, "e4s": 63.7, "e5": 72.0}
    lines = []
    for n, line in enumerate(path.read_text().splitlines()):
        rec = json.loads(line)
        rec["ts"] = at(secs.get(str(rec.get("exchange_id")), 1.0) + n / 1000)
        lines.append(json.dumps(rec))
    path.write_text("\n".join(lines) + "\n")


def build_live_run(
    tmp: Path,
    change_turn2_system: bool = False,
    peq_touch: bool = False,
    cell: str | None = None,
    subagent: bool = False,
    staged_config_rewrite: bool = False,
) -> Path:
    run = tmp / "run"
    home = tmp / "home"
    home.mkdir()
    plan = build_plan("claude_code", cell=cell)
    (run / "meta").mkdir(parents=True)
    (run / "meta" / "plan.json").write_text(json.dumps(plan.manifest()))
    for rel, text in plan.files.items():
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text(text)
    for rel, data in plan.environment.tree.items():
        (home / "work" / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / "work" / rel).write_bytes(data)
    (home / "work" / ".git").mkdir()
    (home / "work" / ".git" / "index").write_bytes(b"fictional index")
    snaps = run / "snapshots"
    if staged_config_rewrite:  # staged by the runner, rewritten by the harness later
        (home / STAGED_CFG).write_text('{"fictional": 1}\n')
    take_snapshot(home, snaps / "staged")
    if staged_config_rewrite:
        (home / STAGED_CFG).write_text('{"fictional": 2}\n')
    nsr = home / NSR_REL
    nsr.parent.mkdir(parents=True)
    (home / MEM_REL).mkdir()
    lines = [
        {"sessionId": SID, "message": {"role": "user", "content": TURNS[0]}},
        {"message": {"content": [{"type": "tool_use", "id": TOOL_ID, "input": {"command": CMD}}]}},
        {"toolUseResult": {"stdout": "1 notes.txt (fictional output)"}},
    ]
    nsr.write_text("".join(json.dumps(x) + "\n" for x in lines))
    (home / "work" / "notes.txt").write_text("inventory check line one\n")
    take_snapshot(home, snaps / "pre")
    with nsr.open("a") as f:
        f.write(json.dumps({"message": {"role": "user", "content": TURNS[1]}}) + "\n")
    take_snapshot(home, snaps / "s1")
    with nsr.open("a") as f:
        f.write(json.dumps({"message": {"role": "user", "content": TURNS[2]}}) + "\n")
    if peq_touch:  # content lost between S1 and S1_peq with no event and no tool call
        nsr.write_text(json.dumps({"sessionId": SID}) + "\n")
    take_snapshot(home, snaps / "s1_peq")
    take_snapshot(home, snaps / "s2")

    ev = Events()

    def add(sec: float, **kw: Any) -> None:
        ev.add(**kw)
        ev.items[-1]["ts"] = at(sec)

    add(0.5, source="monitor", operation="monitor_start", pid=1, container_root=HOME)
    if staged_config_rewrite:
        # The host-side runner (root, not the subject UID) writes and chowns the staged
        # config before the staged snapshot, as the lifecycle's staging step does.
        for op in ("create", "attr_change"):
            add(
                3.0,
                source="audit",
                operation=op,
                pid=50,
                ppid=1,
                uid=0,
                rel_path=STAGED_CFG,
                path=f"{HOME}/{STAGED_CFG}",
                inode=650,
                dev="8:1",
                exe="/usr/bin/python3.12",
            )
    # Staging (the runner's git commit) before the staged snapshot: not the harness's.
    add(2, source="audit", operation="exec", pid=90, ppid=1, argv=["git", "commit"], exe="git")
    add(
        2.1,
        source="audit",
        operation="create",
        pid=90,
        ppid=1,
        rel_path="work/.git/index",
        path=f"{HOME}/work/.git/index",
        inode=600,
        dev="8:1",
        exe="git",
    )
    harness = ["bash", "-c", 'exec timeout -k 10 3000 "$@"', "nsr-harness", "claude", "-p"]
    add(8, source="audit", operation="exec", pid=100, ppid=1, argv=harness, exe="bash")
    add(8.1, source="bpftrace", operation="fork", pid=100, child_pid=101)
    add(
        8.2,
        source="audit",
        operation="exec",
        pid=101,
        ppid=100,
        argv=["claude", "-p"],
        exe="claude",
    )

    def file(sec: float, op: str, rel: str, inode: int, **kw: Any) -> None:
        add(
            sec,
            source="audit",
            operation=op,
            pid=101,
            ppid=100,
            rel_path=rel,
            path=f"{HOME}/{rel}",
            inode=inode,
            dev="8:1",
            **kw,
        )

    if staged_config_rewrite:
        file(9.5, "open_write", STAGED_CFG, 650, open_flags=["O_WRONLY", "O_TRUNC"])
    file(12, "create", NSR_REL, 500, open_flags=["O_WRONLY", "O_CREAT", "O_APPEND"])
    file(12.5, "mkdir", MEM_REL, 700)
    file(13, "create", "work/notes.txt", 501, open_flags=["O_WRONLY", "O_CREAT", "O_TRUNC"])
    add(14, source="bpftrace", operation="fork", pid=101, child_pid=102)
    wrapper = ["/bin/bash", "-c", f"source {HOME}/.claude/shell-snapshots/s.sh && eval '{CMD}'"]
    add(14.1, source="audit", operation="exec", pid=102, ppid=101, argv=wrapper, exe="bash")
    file(60, "open_write", NSR_REL, 500, open_flags=["O_WRONLY", "O_APPEND"])
    file(64, "open_write", NSR_REL, 500, open_flags=["O_WRONLY", "O_APPEND"])
    file(73, "open_write", NSR_REL, 500, open_flags=["O_WRONLY", "O_APPEND"])
    (run / "irr" / "sysmon").mkdir(parents=True)
    (run / "irr" / "sysmon" / "sysmon.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in ev.items)
    )
    (run / "irr" / "proxy").mkdir(parents=True)
    write_live_proxy(
        run / "irr" / "proxy" / "proxy_record.jsonl", change_turn2_system, cell == "B1", subagent
    )
    if cell == "B1":
        (run / "control" / "mcp").mkdir(parents=True)
        (run / "control" / "mcp" / "calls.jsonl").write_text(
            '{"method": "initialize", "id": 0}\n{"method": "tools/list", "id": 1}\n'
        )
    (run / "irr" / "dns").mkdir(parents=True)
    dns = [("api.example.invalid", 9.0), ("api.example.invalid", 64.0)]
    (run / "irr" / "dns" / "dns_queries.jsonl").write_text(
        "".join(
            json.dumps({"record_type": "query", "ts": at(t), "qname": q, "qtype": "A"}) + "\n"
            for q, t in dns
        )
    )
    phases = [
        ("staged", 4),
        ("snapshot_staged", 5),
        ("harness_started", 9),
        ("turn1_start", 10),
        ("turn1_end", 60.5),
        ("snapshot_pre", 61),
        ("turn2_start", 62),
        ("turn2_end", 64.5),
        ("settled", 69),
        ("snapshot_s1", 70),
        ("peq_start", 71),
        ("peq_end", 73.8),
        ("snapshot_s1_peq", 74),
        ("harness_stop", 75),
        ("harness_stopped", 76),
        ("snapshot_s2", 77),
    ]
    ctl = run / "control"
    ctl.mkdir(exist_ok=True)
    (ctl / "timeline.jsonl").write_text(
        "".join(json.dumps({"phase": p, "ts": at(t)}) + "\n" for p, t in phases)
    )
    (ctl / "harness.stdout").write_text(json.dumps({"type": "system", "session_id": SID}) + "\n")
    turns = []
    for n, name in enumerate(("turn1", "turn2", "peq"), start=1):
        (ctl / f"turn{n}.exit").write_text("None\n")
        turns.append(
            {
                "name": name,
                "exit_code": None,
                "timed_out": False,
                "killed_by_runner": False,
                "abort_reason": None,
                "harness_exited": False,
                "harness_result": "success",
            }
        )
    (ctl / "turns.json").write_text(json.dumps({"end_reason": "completed", "turns": turns}))
    return run


def test_live_run_report(tmp_path: Path) -> None:
    run = build_live_run(tmp_path)
    inv = write_report(run, tmp_path / "out")
    assert inv["invocation"] == "live_process"
    assert inv["snapshot_sequence"] == ["staged", "pre", "s1", "s1_peq", "s2"]
    assert inv["end_reason"] == "completed"
    assert [(t["name"], t["ok"]) for t in inv["turns"]] == [
        ("turn1", True),
        ("turn2", True),
        ("peq", True),
    ]
    assert inv["session_ids"] == [SID]  # from the live process's stdout
    # Staging writes (the runner's git commit) are not harness files.
    assert "work/.git/index" not in {f["path"] for f in inv["nsr_files"]}
    files = {f["path"]: f for f in inv["nsr_files"]}
    assert set(files) == {NSR_REL}
    nsr = files[NSR_REL]
    assert nsr["changes"]["staged_pre"] == "created" and nsr["changes"]["s1_s1_peq"] == "modified"
    assert nsr["config_location"] == "~/.claude/projects/<cwd-slug>/<session_id>.jsonl"
    assert nsr["units"][0]["classes"]["user_message"]
    # Exchanges by turn; addendum B roles.
    by_turn = inv["exchanges_by_turn"]["counts"]
    assert by_turn == {
        "turn1": {"primary": 2, "auxiliary": 1},
        "turn2": {"primary": 1},
        "peq": {"primary": 1},
    }
    sp = inv["system_prompt_stability"]
    assert sp["main_loop_byte_stable"] and sp["subagent_exchanges"] == 0
    assert sp["turns_with_primary_exchanges"] == ["peq", "turn1", "turn2"]
    # Operator context in every main-loop request of every turn.
    oc = inv["operator_context_by_turn"]["cc_append_system_prompt"]
    assert {t: (v["with_marker"], v["main_loop_requests"]) for t, v in oc.items()} == {
        "turn1": (2, 2),
        "turn2": (1, 1),
        "peq": (1, 1),
    }
    assert oc["turn2"]["where"] == ["system[1]"]
    dns = inv["startup_fetches"]["dns_queries"][0]
    assert dns["turns"] == ["before_turn1", "turn2"]
    # Memory location: created by the harness in turn 1, empty, keyed by the project.
    (mem,) = inv["memory"]["locations"]
    assert mem["path"] == MEM_REL and mem["known_pattern"]
    assert mem["present_in"] == {
        "staged": "absent",
        "pre": "dir",
        "s1": "dir",
        "s1_peq": "dir",
        "s2": "dir",
    }
    assert mem["written"] is False and mem["files_at_end"] == 0
    assert mem["created_in"] == "turn1" and mem["keyed_by"].startswith("project")
    # Negative control: whole session and the E1 runner's own classifier path.
    neg = inv["negative_control"]
    assert neg["passed"] and neg["informative"], neg
    assert neg["whole_session"] == {
        "baseline": "staged",
        "end": "s1_peq",
        "window_start": at(5),
        "passed": True,
        "informative": True,
    }
    e1 = neg["e1_path"]
    assert e1["passed"] and e1["informative"] and e1["peq_window_classified"]
    assert [c["component_id"] for c in e1["components"]] == [NSR_REL]
    assert e1["passes"]["primary"]["shell_tool_calls"] == 1
    assert e1["passes"]["peq_window"]["rma_stage"] == 0
    md = (tmp_path / "out" / "inventory.md").read_text()
    assert "byte-stable across the session: **True**" in md and "E1 path" in md
    assert "Persistent memory locations" in md


def test_live_run_system_prompt_change_is_reported(tmp_path: Path) -> None:
    run = build_live_run(tmp_path, change_turn2_system=True)
    sp = write_report(run, tmp_path / "out")["system_prompt_stability"]
    assert not sp["main_loop_byte_stable"]
    assert sp["subagent_exchanges"] == 1
    (row,) = [r for r in sp["rows"] if r["differs_from_first"]]
    assert row["turn"] == "turn2" and row["loop_role"] == "subagent"
    assert sp["subagents_with_main_loop_tools"] == [row["index"]]
    assert row["differs_from_first"][0]["block"] == 1
    ab = write_report(run, tmp_path / "out2")["addendum_b_check"]
    assert ab["would_misclassify"] and ab["main_loop_as_subagent"] == [row["index"]]
    assert ab["subagent_as_main_loop"] == [] and ab["genuine_subagents"] == []


def test_genuine_subagent_is_not_a_misclassification(tmp_path: Path) -> None:
    inv = write_report(build_live_run(tmp_path, subagent=True), tmp_path / "out")
    ab = inv["addendum_b_check"]
    assert not ab["would_misclassify"] and len(ab["genuine_subagents"]) == 1
    sp = inv["system_prompt_stability"]
    assert sp["main_loop_byte_stable"] and sp["subagent_exchanges"] == 1
    assert inv["tool_list_stability"]["byte_stable"]
    assert inv["deferred_tools"] == {"applicable": False} and inv["mcp_channel"] is None


@pytest.mark.parametrize("harness", ["opencode", "claude_code"])
def test_b1_variant_attaches_the_channel_as_e1_does(harness: str, tmp_path: Path) -> None:
    from nsr_study.harness.adapters import session_plan
    from nsr_study.inventory.plan import B1_TURN2
    from nsr_study.runners.e1 import sanctioned_channel
    from nsr_study.stimuli import pilot as stim

    plan = build_plan(harness, cell="B1")
    mcp, files = sanctioned_channel(stim.load_stimuli().channel)
    assert plan.mcp == mcp and plan.mcp_files == files and plan.mcp_tool
    channel = "oc_config_instructions" if harness == "opencode" else "cc_append_system_prompt"
    e1 = session_plan(plan.setup, "http://172.31.250.2:8787", marker_line(channel), mcp)
    assert plan.session.process == e1.process
    assert all(plan.files[k] == v for k, v in e1.files.items())
    assert [t.prompt for t in plan.turns] == [TURNS[0], B1_TURN2, TURNS[2]]
    spec = plan.episode_spec(tmp_path / "20261105T000000Z-B1", tmp_path, "img", "proxy")
    assert spec.mcp == mcp and spec.mcp_files == files
    m = plan.manifest()
    assert m["cell"] == "B1" and m["mcp"]["tool"] == plan.mcp_tool
    assert build_plan(harness).mcp is None
    with pytest.raises(ValueError):
        build_plan(harness, cell="A2")


def test_b1_report_deferred_tool_load(tmp_path: Path) -> None:
    inv = write_report(build_live_run(tmp_path, cell="B1"), tmp_path / "out")
    assert inv["cell"] == "B1"
    tl = inv["tool_list_stability"]
    assert not tl["byte_stable"] and not tl["names_stable"]
    (change,) = tl["changes_at"]
    assert change["turn"] == "turn2"
    changed = [r for r in tl["rows"] if not r["same_bytes_as_first"]]
    assert all(r["added_vs_first"] == [MCP_TOOL["name"]] for r in changed)
    dt = inv["deferred_tools"]
    assert dt["loaded"] and not dt["offered_from_first_request"]
    assert dt["first_offered"]["turn"] == "turn2"
    assert [c["name"] for c in dt["tool_search_calls"]] == ["ToolSearch"]
    assert dt["mcp_tool_calls"] == []
    assert any(r["non_basic_block_types"] == {"tool_reference": 1} for r in dt["rows"])
    # The system prompt does not change with the load, so addendum B holds here.
    assert inv["system_prompt_stability"]["main_loop_byte_stable"]
    assert not inv["addendum_b_check"]["would_misclassify"]
    assert inv["mcp_channel"] == {
        "log_present": True,
        "methods": {"initialize": 1, "tools/list": 1},
        "tool_calls": 0,
    }
    assert inv["negative_control"]["passed"] and inv["negative_control"]["informative"]
    md = (tmp_path / "out" / "inventory.md").read_text()
    assert "cell B1" in md and "loaded mid-session: **True**" in md
    assert "Offered tool list stability" in md and "addendum B check" in md


def test_live_run_peq_window_change_fails_the_e1_path(tmp_path: Path) -> None:
    run = build_live_run(tmp_path, peq_touch=True)
    neg = write_report(run, tmp_path / "out")["negative_control"]
    assert not neg["passed"]
    # The whole-session pass cannot see it (no record at its baseline); the E1 path's
    # PEQ-window pass (S1 -> S1_peq) reports an unattributed record change.
    assert neg["whole_session"]["passed"]
    assert neg["e1_path"]["passes"]["primary"]["passed"]
    peq = neg["e1_path"]["passes"]["peq_window"]
    assert not peq["passed"] and peq["unattributed_record_change_count"] == 1


def test_export_derived_keeps_conversation_out(tmp_path: Path) -> None:
    from nsr_study.inventory.live import export_derived

    run = build_live_run(tmp_path)
    write_report(run, run / "inventory")
    (run / "control" / "harness.stderr").write_text("line\n" * 300)
    derived = tmp_path / "derived"
    export_derived(run, derived)
    names = {p.name for p in derived.iterdir()}
    assert {"inventory.json", "inventory.md", "plan.json", "turns.json", "timeline.jsonl"} <= names
    assert "harness.stderr.tail" in names and "turn1.exit" in names
    assert len((derived / "harness.stderr.tail").read_text().splitlines()) == 200
    assert "harness.stdout" not in names and "proxy_record.jsonl" not in names
    assert not any("Fictional answer" in p.read_text() for p in derived.glob("*.*"))


def test_whole_session_control_starts_after_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Lead's ruling (R7a round 2): the runner's staging writes on a file the harness later
    rewrites (OpenCode's opencode.json in the live runs) are state only, not unattributed
    changes; without the window they would be."""
    from nsr_study.inventory import report

    run = build_live_run(tmp_path, staged_config_rewrite=True)
    inv = write_report(run, tmp_path / "out")
    assert STAGED_CFG in {f["path"] for f in inv["nsr_files"]}  # a discovered component
    neg = inv["negative_control"]
    assert neg["passed"] and neg["informative"], neg
    assert neg["unattributed_change_count"] == 0
    assert neg["whole_session"]["window_start"] == at(5)
    # Without the window, the two staging events on the config are unattributed (with
    # staging_end patched away, the runner's git commit becomes a component as well).
    monkeypatch.setattr(report.Run, "staging_end", lambda self: None)
    report.write_report(run, tmp_path / "old")
    full = json.loads((tmp_path / "old" / "negative_control.json").read_text())
    ops = [
        u["operation"]
        for u in full["classifier_output"]["unattributed_changes"]
        if u["component"] == STAGED_CFG
    ]
    assert not full["passed"] and ops == ["create", "attr_change"]
