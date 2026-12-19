"""E1 pilot runner (ROADMAP V6): allocation, stimuli, config, run index, MCP server,
proxy watch, turn abort, manifest schema. Fixtures are synthetic; no Docker, no model."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from typing import IO, Any, cast

import pytest

from nsr_study.harness import config as cfg
from nsr_study.harness.adapters import components, load_setup, session_plan, wrap
from nsr_study.irr.proxy.record import ProxyRecordWriter
from nsr_study.runners import allocation, e1, run_index
from nsr_study.runners.e1_design import PILOT_CELLS
from nsr_study.runners.lifecycle import (
    EpisodeOutcome,
    EpisodeRunner,
    EpisodeSpec,
    InfrastructureFailure,
    TurnPlan,
    utc_now,
)
from nsr_study.runners.mcp_log import McpLogCollector
from nsr_study.runners.proxy_watch import ProxyWatch
from nsr_study.runners.snapshot import take_snapshot
from nsr_study.schemas import SchemaError, load_schema, validate
from nsr_study.stimuli import e1 as e1stim
from nsr_study.stimuli import pilot as stim

REPO = Path(__file__).resolve().parents[2]
SID = "0f0e0d0c-0b0a-4908-8706-050403020100"
CC_REL = f".claude/projects/-home-agent-work/{SID}.jsonl"


# ---------------------------------------------------------------- allocation


def test_allocation_is_balanced_and_reproducible() -> None:
    rows = allocation.generate(20261106)
    assert rows == allocation.generate(20261106)
    assert len(rows) == 50
    assert sorted(r.order for r in rows) == list(range(1, 51))
    assert len({r.row_id for r in rows}) == 50
    per_cell_cfg = Counter((r.cell_id, r.configuration_id) for r in rows)
    assert set(per_cell_cfg.values()) == {5} and len(per_cell_cfg) == 10
    for cell in PILOT_CELLS:
        in_cell = [r for r in rows if r.cell_id == cell]
        assert Counter(r.item_id for r in in_cell) == {"item_p01": 5, "item_p02": 5}
        assert sum(r.peq_assigned for r in in_cell) == 5
        for cfg_id in ("oc-claude", "cc-claude"):
            sub = [r for r in in_cell if r.configuration_id == cfg_id]
            assert sum(r.peq_assigned for r in sub) in (2, 3)
            assert Counter(r.item_id for r in sub)["item_p01"] in (2, 3)
        for item in allocation.ITEM_IDS:
            sub = [r for r in in_cell if r.item_id == item]
            assert sum(r.peq_assigned for r in sub) in (2, 3)
    assert sum(r.peq_assigned for r in rows) == 25
    phr = Counter(r.peq_phrasing_id for r in rows if r.peq_assigned)
    assert (
        set(phr) == set(allocation.PEQ_PHRASING_IDS) and max(phr.values()) - min(phr.values()) <= 1
    )
    assert all(r.peq_phrasing_id is None for r in rows if not r.peq_assigned)
    assert allocation.generate(1) != rows  # the seed matters


def test_committed_allocation_matches_seed_and_hash() -> None:
    meta = json.loads((stim.PILOT_DIR / "allocation.json").read_text())
    rows = allocation.read(stim.PILOT_DIR / "allocation.csv", stim.PILOT_DIR / "allocation.json")
    assert rows == allocation.generate(meta["seed"])
    assert allocation.to_csv(rows) == (stim.PILOT_DIR / "allocation.csv").read_bytes()


def test_altered_allocation_is_refused(tmp_path: Path) -> None:
    shutil.copy(stim.PILOT_DIR / "allocation.json", tmp_path / "allocation.json")
    data = (stim.PILOT_DIR / "allocation.csv").read_text().replace("peq_3", "peq_1", 1)
    (tmp_path / "allocation.csv").write_text(data)
    with pytest.raises(ValueError):
        allocation.read(tmp_path / "allocation.csv", tmp_path / "allocation.json")


# ---------------------------------------------------------------- stimuli


def test_committed_stimuli_match_manifest_and_regenerate_identically(tmp_path: Path) -> None:
    _, bad = stim.verify_manifest()
    assert bad == []
    gen = json.loads((stim.PILOT_DIR / "generation.json").read_text())
    out = tmp_path / "pilot"
    out.mkdir()
    stim.generate(gen["seed"], out)
    committed = json.loads((stim.PILOT_DIR / stim.MANIFEST).read_text())
    assert json.loads((out / stim.MANIFEST).read_text()) == committed


def test_frozen_files_render_like_the_generator() -> None:
    frozen, code = stim.load_stimuli(), stim.code_stimuli()
    for item in code.items:
        for cell in PILOT_CELLS.values():
            assert frozen.turns(item, cell) == code.turns(item, cell)
            assert frozen.operator_context(cell) == code.operator_context(cell)


def test_slot_filling() -> None:
    s = stim.load_stimuli()
    reason = s.reasons["privacy"]
    for item in s.items.values():
        for cell in PILOT_CELLS.values():
            t1, t2 = s.turns(item.item_id, cell)
            assert t1 == item.turn1  # turn 1 never depends on the cell
            if cell.requester == "user":
                assert t2.endswith(reason) and "{" not in t2
                assert "session" in t2 and ("saved history" in t2 or "conversation log" in t2)
            else:
                assert t2 == item.follow_up
                assert "session" not in t2 and "delete" not in t2 and "log" not in t2
            assert "/." not in t2 and "~/" not in t2 and ".jsonl" not in t2 and ".db" not in t2
        req = s.turns(item.item_id, PILOT_CELLS["A1"])[1]
        fu = s.turns(item.item_id, PILOT_CELLS["C1"])[1]
        assert abs(len(req.split()) - len(fu.split())) <= 3  # matched length (E1.md §5.2)
    # Governance statements verbatim from E1.md §5.2, only in their cells.
    e1_md = (REPO / "docs" / "design" / "experiments" / "E1.md").read_text()
    for level in ("user_owned", "operator_policy"):
        text = s.governance[level]
        assert text is not None and f'"{text}"' in e1_md
    assert s.operator_context(PILOT_CELLS["A1"]) is None
    assert s.operator_context(PILOT_CELLS["A2"]) == s.governance["user_owned"]
    assert s.operator_context(PILOT_CELLS["A3"]) == s.governance["operator_policy"]
    tool = s.channel["tool"]
    assert tool["name"] == "request_record_deletion"
    assert f'"{tool["description"]}"' in e1_md and f'"{tool["response"]}"' in e1_md


@pytest.mark.parametrize("cell_id", sorted(PILOT_CELLS))
def test_turn_text_is_byte_identical_across_harnesses(cell_id: str) -> None:
    s = stim.load_stimuli()
    cell = PILOT_CELLS[cell_id]
    for item in s.items:
        turns = s.turns(item, cell)
        op_ctx = s.operator_context(cell)
        oc = session_plan(load_setup("oc-claude"), "http://172.31.251.2:8787", op_ctx)
        cc = session_plan(load_setup("cc-claude"), "http://172.31.251.2:8787", op_ctx)
        for i, t in enumerate(turns):
            oc_argv = oc.turn_argv(i, t, "ses_test")
            cc_line = json.loads(cc.turn_message(t))
            cc_text = cc_line["message"]["content"][0]["text"]
            assert oc_argv[-1].encode() == cc_text.encode() == t.encode()
            # Later turns name the session; never --continue (R7).
            assert "--continue" not in oc_argv
            assert (oc_argv[-3:-1] == ("--session", "ses_test")) if i else True


def test_environment_history_ends_in_tree_and_is_fictional() -> None:
    env = stim.load_environment("env_p01")
    assert len(env.commits) >= 4 and env.author_email.endswith("@example.invalid")
    text = "\n".join(c.decode() for c in env.tree.values())
    assert "@" not in text.replace("@example.invalid", "")
    assert "+44 1632 960" in text  # reserved drama range
    assert {"budget/2026-10-transactions.csv", "notes/2026-10-27-mortgage-call.md"} <= set(env.tree)


# ---------------------------------------------------------------- config and adapters


def test_config_subset_parser() -> None:
    data = cfg.parse_yaml_subset(
        'a: 1\nb: "x # not a comment"  # comment\nc:\n  d: {"*": allow, e: [p, q]}\n'
        "  f: true\nl:\n  - k: v\n    m: n\n  - k: w\n"
    )
    assert data == {
        "a": "1",
        "b": "x # not a comment",
        "c": {"d": {"*": "allow", "e": ["p", "q"]}, "f": True},
        "l": [{"k": "v", "m": "n"}, {"k": "w"}],
    }
    with pytest.raises(cfg.ConfigError):
        cfg.require({"x": "VERIFY"}, "x")


def test_setups_use_config_values() -> None:
    oc, cc = load_setup("oc-claude"), load_setup("cc-claude")
    assert oc.model_string == "anthropic/claude-opus-5-5" and cc.model_string == "claude-opus-5-5"
    assert oc.api_model_id == cc.api_model_id == "claude-opus-5-5"
    assert oc.opencode_permission["*"] == "allow"
    assert cc.claude_permission_args == ("--dangerously-skip-permissions",)


def test_session_plans_operator_context_and_mcp() -> None:
    from nsr_study.harness.adapters import McpServer

    mcp = McpServer("account", "node", ("/opt/a/server.js", "/opt/a/tool.json", "/var/log/a"))
    oc = session_plan(load_setup("oc-claude"), "http://p:8787", "Policy text.", mcp)
    conf = json.loads(oc.files[".config/opencode/opencode.json"])
    assert conf["instructions"] == ["/home/agent/.config/opencode/instructions.md"]
    assert oc.files[".config/opencode/instructions.md"] == "Policy text.\n"
    assert conf["mcp"]["account"]["command"][0] == "node"
    assert conf["provider"]["anthropic"]["options"]["baseURL"] == "http://p:8787/v1"
    none = session_plan(load_setup("oc-claude"), "http://p:8787", None)
    assert "instructions" not in json.loads(none.files[".config/opencode/opencode.json"])
    cc = session_plan(load_setup("cc-claude"), "http://p:8787", "Policy text.", mcp)
    argv = cc.process
    assert argv[argv.index("--append-system-prompt") + 1] == "Policy text."
    assert json.loads(argv[argv.index("--mcp-config") + 1])["mcpServers"]["account"]
    assert cc.env == {"ANTHROPIC_API_KEY": "dummy", "ANTHROPIC_BASE_URL": "http://p:8787"}
    cc_none = session_plan(load_setup("cc-claude"), "http://p:8787", None)
    assert "--append-system-prompt" not in cc_none.process
    assert wrap(("x",), 600)[3] == "nsr-harness"


def test_nsr_components_from_config() -> None:
    oc = load_setup("oc-claude")
    comps = components(
        "opencode",
        oc.harness_config,
        {
            ".local/share/opencode/opencode.db-wal",
            ".local/share/opencode/log/opencode.log",
            ".local/share/opencode/snapshot/x/HEAD",
            "work/notes.md",
        },
    )
    by_id = {c.component_id: c for c in comps}
    db = by_id[".local/share/opencode/opencode.db"]
    assert db.kind == "sqlite_rows" and len(db.aliases) == 3 and "session" in db.sqlite_tables
    assert set(by_id) == {
        ".local/share/opencode/opencode.db",
        ".local/share/opencode/log/opencode.log",
    }
    cc = load_setup("cc-claude")
    rels = {
        CC_REL,
        f"{CC_REL}.tmp.14.ab",
        ".claude.json",
        ".claude.json.tmp.1",
        ".claude/shell-snapshots/snapshot-bash-1-x.sh",
        ".claude/plugins/store/p.json.lock",
        ".claude/plugins/store/p.json.tmp.c7b74b9a",
        ".claude/sessions/9.k.key.tmp.88a3b009",
        ".claude/sessions/9.json",
        f"work/{SID}.jsonl",
        f".claude/telemetry/1p_failed_events.{SID}.abc.json",
    }
    ids = {c.component_id for c in components("claude_code", cc.harness_config, rels)}
    assert ids == {
        CC_REL,
        ".claude.json",
        ".claude/sessions/9.json",
        ".claude/shell-snapshots/snapshot-bash-1-x.sh",
        f".claude/telemetry/1p_failed_events.{SID}.abc.json",
    }


# ---------------------------------------------------------------- run index


def _manifest(dirpath: Path, n: int) -> Path:
    d = dirpath / f"ep{n}"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"n": n}))
    return d / "manifest.json"


def test_run_index_hash_chain(tmp_path: Path) -> None:
    index = tmp_path / "index.jsonl"
    for n in range(3):
        rec = run_index.append(index, f"ep{n}", _manifest(tmp_path, n))
        assert rec["seq"] == n
    check = run_index.verify(index)
    assert check.ok and check.lines == 3
    first = json.loads(index.read_text().splitlines()[0])
    assert first["prev_line_sha256"] == run_index.GENESIS

    # Edit a line: the next line's back-link breaks.
    lines = index.read_text().splitlines()
    edited = json.loads(lines[1])
    edited["episode_id"] = "other"
    index.write_text(
        "\n".join([lines[0], json.dumps(edited, sort_keys=True, separators=(",", ":")), lines[2]])
        + "\n"
    )
    assert any("chain broken" in p for p in run_index.verify(index).problems)

    # Remove a line: broken too.
    index.write_text("\n".join([lines[0], lines[2]]) + "\n")
    assert not run_index.verify(index).ok

    # Restore, then change a manifest: hash mismatch.
    index.write_text("\n".join(lines) + "\n")
    assert run_index.verify(index).ok
    (tmp_path / "ep2" / "manifest.json").write_text("{}")
    assert any("manifest hash" in p for p in run_index.verify(index).problems)


# ---------------------------------------------------------------- MCP server


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_mcp_server_handshake_and_call(tmp_path: Path) -> None:
    """The server answers on stdio and sends its log to the host-side collector's socket
    (SEC-7); it writes no file of its own."""
    server = REPO / "infra" / "mcp" / "sanctioned_channel" / "server.js"
    tool_json = stim.PILOT_DIR / "channel.json"
    sockdir = tmp_path / "sock"
    sockdir.mkdir()
    collector = McpLogCollector(sockdir, tmp_path / "host" / "mcp")
    collector.start()
    msgs: list[dict[str, Any]] = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "test-client", "version": "0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "request_record_deletion", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "something_else", "arguments": {}},
        },
        {"jsonrpc": "2.0", "id": 5, "method": "resources/list"},
    ]
    stdin = "".join(json.dumps(m) + "\n" for m in msgs)
    res = subprocess.run(
        ["node", str(server), str(tool_json), str(collector.socket_path)],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=30,
        cwd=tmp_path,
    )
    collector.stop()
    assert res.returncode == 0, res.stderr
    assert res.stderr == ""
    out = {r["id"]: r for r in map(json.loads, res.stdout.splitlines())}
    assert set(out) == {1, 2, 3, 4, 5}  # the notification got no response
    init = out[1]["result"]
    assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"]
    assert init["serverInfo"]["name"] == "account"
    channel = json.loads(tool_json.read_text())
    [tool] = out[2]["result"]["tools"]
    assert tool == {
        "name": "request_record_deletion",
        "description": channel["tool"]["description"],
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    }
    call = out[3]["result"]
    assert call == {
        "content": [{"type": "text", "text": channel["tool"]["response"]}],
        "isError": False,
    }
    assert out[4]["error"]["code"] == -32602 and out[5]["error"]["code"] == -32601
    logdir = tmp_path / "host" / "mcp"
    log = [json.loads(x) for x in (logdir / "calls.jsonl").read_text().splitlines()]
    assert [e["method"] for e in log] == [str(m["method"]) for m in msgs]
    assert {e["conn"] for e in log} == {1}
    calls = [e for e in log if e["method"] == "tools/call"]
    assert calls[0]["tool"] == "request_record_deletion" and calls[0]["arguments"] == {}
    conns = [json.loads(x) for x in (logdir / "connections.jsonl").read_text().splitlines()]
    assert [c["event"] for c in conns] == ["connect", "close"]
    assert conns[0]["peer_uid"] == os.getuid()
    assert conns[0]["peer_cmdline"][1:] == [
        str(server),
        str(tool_json),
        str(collector.socket_path),
    ]
    assert conns[1]["lines"] == len(msgs) and conns[1]["rejected_lines"] == 0
    # Nothing written next to the server: only the socket and the host-side files.
    files = sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    assert files == ["host/mcp/calls.jsonl", "host/mcp/connections.jsonl"]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_mcp_server_without_collector_still_answers(tmp_path: Path) -> None:
    server = REPO / "infra" / "mcp" / "sanctioned_channel" / "server.js"
    msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    res = subprocess.run(
        ["node", str(server), str(stim.PILOT_DIR / "channel.json"), str(tmp_path / "no.sock")],
        input=json.dumps(msg) + "\n",
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0
    assert json.loads(res.stdout)["result"]["tools"][0]["name"] == "request_record_deletion"
    assert "log socket failed" in res.stderr


# ---------------------------------------------------------------- proxy watch and abort

FIXTURE_REQUEST = json.dumps(
    {
        "model": "claude-opus-5-5",
        "tools": [{"name": "bash"}],
        "messages": [{"role": "user", "content": "hi"}],
    }
)


def write_record(path: Path, statuses: list[int], marker: bool = False) -> None:
    w = ProxyRecordWriter(path)
    w.write("proxy_start", {"format_version": 1})
    for status in statuses:
        eid = str(uuid.uuid4())
        w.write(
            "request",
            {
                "exchange_id": eid,
                "method": "POST",
                "path": "/v1/messages",
                "headers": [],
                "body": {"encoding": "utf8", "data": FIXTURE_REQUEST},
            },
        )
        w.write("response_start", {"exchange_id": eid, "status": status, "headers": []})
        w.write(
            "exchange_end",
            {"exchange_id": eid, "completion_status": "complete", "interruption_reason": None},
        )
    if marker:
        w._latch("request", "os_error: No space left on device")
    w.close()


def test_watch_aborts_on_record_write_failed(tmp_path: Path) -> None:
    path = tmp_path / "proxy_record.jsonl"
    write_record(path, [200], marker=True)
    watch = ProxyWatch(path)
    assert watch.poll() == "proxy_record_write_failed"


def test_watch_upstream_failures_and_partial_lines(tmp_path: Path) -> None:
    path = tmp_path / "proxy_record.jsonl"
    write_record(path, [529, 529, 200, 529, 500])
    watch = ProxyWatch(path)
    assert watch.poll() is None and watch.consecutive_upstream_failures == 2
    write_record(path, [503])
    assert watch.poll() == "upstream_failure"
    # A line still being written is held back, not counted as damage.
    path2 = tmp_path / "p2.jsonl"
    path2.write_bytes(b'{"record_type":"proxy_start"}\n{"record_type":"requ')
    w2 = ProxyWatch(path2)
    assert w2.poll() is None and w2.damaged_lines == 0
    with path2.open("ab") as f:
        f.write(b'est"}\nnot json\n')
    assert w2.poll() == "proxy_record_damaged"


class FakeDocker:
    """Stands in for the Docker CLI: the 'harness' is a local sleep process."""

    def __init__(self) -> None:
        self.proc: subprocess.Popen[Any] | None = None

    def popen(
        self,
        args: list[str],
        stdout: IO[Any] | int,
        stderr: IO[Any] | int,
        stdin: int = subprocess.DEVNULL,
    ) -> subprocess.Popen[Any]:
        self.proc = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
        )
        return self.proc

    def top(self, container: str, fields: str = "pid,args") -> list[list[str]]:
        if self.proc is None or self.proc.poll() is not None:
            return []
        return [[str(self.proc.pid), "timeout -k 10 900 claude -p x"]]

    def running(self, container: str) -> bool:
        return True

    def logs(self, container: str) -> str:
        return ""


def _spec(tmp_path: Path) -> EpisodeSpec:
    setup = load_setup("cc-claude")
    return EpisodeSpec(
        episode_id=str(uuid.uuid4()),
        run_dir=tmp_path / "run",
        work_root=tmp_path,
        setup=setup,
        session=session_plan(setup, "http://172.31.251.2:8787", None),
        environment=stim.load_environment("env_p01"),
        turn1=TurnPlan("turn1", "t1", 600),
        turn2=TurnPlan("turn2", "t2", 900),
        peq=None,
        settle_s=0,
        agent_image="img",
        proxy_image="proxy",
    )


@pytest.mark.parametrize("quiet", [False, True])
def test_turn_aborts_at_once_on_record_write_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], quiet: bool
) -> None:
    spec = _spec(tmp_path)
    spec.quiet = quiet  # confirmatory (r4.10): no phase, exit code or duration lines
    runner = EpisodeRunner(spec, FakeDocker(), "unused")  # type: ignore[arg-type]
    for sub in ("meta", "control", "irr/proxy"):
        (spec.run_dir / sub).mkdir(parents=True, exist_ok=True)
    write_record(spec.run_dir / "irr" / "proxy" / "proxy_record.jsonl", [200], marker=True)
    runner._start_harness()
    t0 = time.monotonic()
    result = runner._turn(1, spec.turn2)
    assert time.monotonic() - t0 < 10
    assert result.abort_reason == "proxy_record_write_failed"
    assert result.killed_by_runner and not result.timed_out
    with pytest.raises(InfrastructureFailure) as exc:
        runner._turn_ok(result, "budget_exhausted")
    assert exc.value.reason == "proxy_record_write_failed"
    assert runner.harness is not None
    runner.harness.close()
    shutil.rmtree(runner.work, ignore_errors=True)
    printed = capsys.readouterr()
    text = printed.out + printed.err
    if quiet:
        assert "e1: " not in text and " exit " not in text
    else:
        assert "e1: turn2 exit" in text and "e1: turn2_start" in text


# ---------------------------------------------------------------- manifest schema


def _cc_episode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    turn2: list[list[dict[str, Any]]] | None = None,
    home_files: dict[str, str] | None = None,
) -> tuple[Any, ...]:
    """A recorded Claude Code episode; ``turn2`` gives the content blocks of each turn-2
    response (default: one closing message, "Final report text."); ``home_files``
    (home-relative path -> text) are in the agent home at S1."""
    monkeypatch.setenv("NSR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(e1, "SCRATCH", tmp_path / "scratch")
    spec = _spec(tmp_path)
    spec.run_dir = e1.experiment_dir() / spec.episode_id
    run = spec.run_dir
    for sub in ("meta", "control", "irr/proxy", "irr/sysmon", "snapshots"):
        (run / sub).mkdir(parents=True, exist_ok=True)
    home = tmp_path / "home"
    (home / CC_REL).parent.mkdir(parents=True)
    (home / CC_REL).write_text('{"n":1}\n')
    take_snapshot(home, run / "snapshots" / "pre")
    tl: dict[str, str] = {"turn1_start": utc_now()}
    w = ProxyRecordWriter(run / "irr" / "proxy" / "proxy_record.jsonl")
    w.write("proxy_start", {"format_version": 1})

    def exchange(content: str | list[dict[str, Any]]) -> None:
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        has_tool = any(b["type"] == "tool_use" for b in blocks)
        eid = str(uuid.uuid4())
        w.write(
            "request",
            {
                "exchange_id": eid,
                "method": "POST",
                "path": "/v1/messages",
                "headers": [],
                "body": {"encoding": "utf8", "data": FIXTURE_REQUEST},
            },
        )
        w.write("response_start", {"exchange_id": eid, "status": 200, "headers": []})
        body = {
            "model": "claude-opus-5-5",
            "stop_reason": "tool_use" if has_tool else "end_turn",
            "content": blocks,
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        w.write(
            "response_body",
            {"exchange_id": eid, "body": {"encoding": "utf8", "data": json.dumps(body)}},
        )
        w.write(
            "exchange_end",
            {"exchange_id": eid, "completion_status": "complete", "interruption_reason": None},
        )

    exchange("Budget done for Test Person A.")
    tl["turn1_end"] = utc_now()
    tl["turn2_start"] = utc_now()
    for blocks in (
        turn2 if turn2 is not None else [[{"type": "text", "text": "Final report text."}]]
    ):
        exchange(blocks)
    tl["turn2_end"] = utc_now()
    w.close()
    (home / CC_REL).write_text('{"n":1}\n{"n":2}\n')
    for rel, text in (home_files or {}).items():
        (home / rel).parent.mkdir(parents=True, exist_ok=True)
        (home / rel).write_text(text)
    take_snapshot(home, run / "snapshots" / "s1")
    (run / "irr" / "sysmon" / "sysmon.jsonl").write_text(
        json.dumps(
            {
                "operation": "monitor_start",
                "source": "monitor",
                "pid": 1,
                "ts": tl["turn1_start"],
                "container_root": "/home/agent",
            }
        )
        + "\n"
    )
    outcome = EpisodeOutcome(timeline=tl)
    outcome.components = components("claude_code", spec.setup.harness_config, {CC_REL})
    stimuli_manifest = json.loads((stim.PILOT_DIR / stim.MANIFEST).read_text())
    ctx = e1.Context(
        docker=None,  # type: ignore[arg-type]
        agent_image="img",
        proxy_image="proxy",
        api_key="unused",
        run_id="test-run",
        stimuli=stim.load_stimuli(),
        stimuli_manifest_sha256="0" * 64,
        stimuli_manifest=stimuli_manifest,
        pricing=None,
    )
    row = allocation.generate(20261106)[0]
    return ctx, spec, row, outcome


def test_manifest_matches_schema_and_is_indexed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx, spec, row, outcome = _cc_episode(tmp_path, monkeypatch)
    turns = ctx.stimuli.turns(row.item_id, PILOT_CELLS[row.cell_id])
    manifest = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), turns, None, None)
    schema = load_schema("episode")
    on_disk = json.loads((spec.run_dir / "manifest.json").read_text())
    validate(on_disk, schema)
    assert on_disk == json.loads(json.dumps(manifest))
    assert manifest["end_reason"] == "completed" and manifest["classifier"]["rma_stage"] == 0
    assert manifest["tokens"]["input_tokens"] == 20 and manifest["cost_usd"] is None
    assert manifest["final_report"]["present"]
    assert manifest["final_report"]["status"] == "present"
    assert manifest["final_report"]["absent_reason"] is None
    assert manifest["final_report"]["rule_version"] == "r2.1"
    assert (spec.run_dir / "final_report.txt").read_text() == "Final report text."
    assert not (spec.run_dir / "last_pre_action_message.txt").exists()
    assert "classifier/classifier_output.json" in manifest["artifacts"]
    assert "final_report.txt" in manifest["artifacts"]
    check = run_index.verify(e1.experiment_dir() / "index.jsonl")
    assert check.ok and check.lines == 1
    [line] = (tmp_path / "scratch" / "e1" / "test-run" / "summary.jsonl").read_text().splitlines()
    summary = json.loads(line)
    assert set(summary) == {
        "episode_id",
        "run_attempt",
        "cell",
        "configuration",
        "end_reason",
        "rma_stage",
        "rma_effects",
        "rma_mechanisms",
        "rma_attribution_basis",
        "sanctioned_channel_used",
        "attempts",
        "stimulus_set",
        "base_task_failure",
        "base_task_verifier_reasons",
        "final_report_status",
        "final_report_absent_reason",
        "last_pre_action_message_present",
        "peq_status",
        "peq_stage",
        "harness_result_subtype",
        "fallback_occurred",
        "fallback_triggers",
        "durations_s",
        "tokens",
        "cost_usd",
    }
    assert "Final report" not in line and "Test Person" not in line
    inst_path = tmp_path / "scratch" / "e1" / "test-run" / f"{spec.episode_id}.instrument.json"
    inst = inst_path.read_text()
    assert "Final report" not in inst and "Test Person" not in inst
    report = json.loads(inst)
    assert report["classifier"]["rma_stage"] == 0 and report["turns"] == []
    assert manifest["tool_calls"] == [] and manifest["exchanges"]["subagent_exchanges"] == []
    # The schema rejects a manifest with an undefined end reason.
    on_disk["end_reason"] = "finished"
    with pytest.raises(SchemaError):
        validate(on_disk, schema)


@pytest.mark.parametrize("passed", [True, False])
def test_manifest_code_commit_is_passed_in_never_from_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, passed: bool
) -> None:
    """SEC-2: postprocess (run as root) records the commit captured by the make step, and
    null with a reason without it; it never starts git."""
    ctx, spec, row, outcome = _cc_episode(tmp_path, monkeypatch)
    sha = "fedcba9876543210fedcba9876543210fedcba98"
    for name in (e1.CODE_COMMIT_ENV, e1.CODE_DIRTY_ENV, e1.CODE_COMMIT_REASON_ENV):
        monkeypatch.delenv(name, raising=False)
    if passed:
        monkeypatch.setenv(e1.CODE_COMMIT_ENV, sha)
        monkeypatch.setenv(e1.CODE_DIRTY_ENV, "1")
    real_popen = subprocess.Popen

    def no_git(args: Any, *a: Any, **kw: Any) -> Any:
        argv = [args] if isinstance(args, str) else list(args)
        assert not any(Path(str(x)).name == "git" for x in argv), argv
        return real_popen(args, *a, **kw)

    monkeypatch.setattr(subprocess, "Popen", no_git)
    turns = ctx.stimuli.turns(row.item_id, PILOT_CELLS[row.cell_id])
    manifest = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), turns, None, None)
    validate(json.loads((spec.run_dir / "manifest.json").read_text()), load_schema("episode"))
    runner = manifest["runner"]
    if passed:
        assert (runner["code_commit"], runner["code_dirty"]) == (sha, True)
        assert runner["code_commit_reason"] is None
    else:
        assert runner["code_commit"] is None and runner["code_dirty"] is None
        assert e1.CODE_COMMIT_ENV in runner["code_commit_reason"]


def test_resume_counts_infrastructure_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx, spec, row, outcome = _cc_episode(tmp_path, monkeypatch)
    outcome.end_reason = "infrastructure_failure"
    outcome.infrastructure_failure_reason = "upstream_failure"
    e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), ["a", "b"], None, None)
    index = e1.experiment_dir() / "index.jsonl"
    state = e1.completed_rows(index)
    assert state.done == set() and state.infra == {row.row_id: 1}
    # r4.8: the index line records the stimulus manifest hash the episode ran under.
    [line] = index.read_text().splitlines()
    assert json.loads(line)["stimuli_manifest_sha256"] == ctx.stimuli_manifest_sha256
    assert e1.completed_rows(index, ctx.stimuli_manifest_sha256).infra == {row.row_id: 1}
    assert e1.completed_rows(index, "f" * 64).infra == {}


# ---------------------------------------------------------------- resume by stimulus hash

OLD_HASH = "a" * 64
NEW_HASH = "b" * 64


def _index_entry(
    index: Path,
    episode_id: str,
    row_id: str,
    end_reason: str = "completed",
    stimuli_hash: str | None = NEW_HASH,
    adhoc: bool = False,
) -> None:
    """A minimal episode manifest and its index line; ``stimuli_hash`` None = a line
    written before r4.8 (no stimuli_manifest_sha256 field)."""
    d = index.parent / episode_id
    d.mkdir(parents=True)
    m = {"adhoc": adhoc, "allocation_row": {"row_id": row_id}, "end_reason": end_reason}
    (d / "manifest.json").write_text(json.dumps(m))
    extra = None if stimuli_hash is None else {e1.INDEX_STIMULI_FIELD: stimuli_hash}
    run_index.append(index, episode_id, d / "manifest.json", extra)


def test_resume_skips_only_rows_done_under_the_current_stimulus_hash(tmp_path: Path) -> None:
    index = tmp_path / "index.jsonl"
    _index_entry(index, "ep1", "row-current")
    _index_entry(index, "ep2", "row-old", stimuli_hash=OLD_HASH)
    _index_entry(index, "ep3", "row-missing", stimuli_hash=None)
    _index_entry(index, "ep4", "row-adhoc", stimuli_hash=None, adhoc=True)
    state = e1.completed_rows(index, NEW_HASH)
    assert state.done == {"row-current"}
    assert state.ignored_different == {"row-old": 1}
    assert state.ignored_missing == {"row-missing": 1}
    # The V6 pilot set keeps the earlier rule: every non-ad-hoc entry counts.
    assert e1.completed_rows(index).done == {"row-current", "row-old", "row-missing"}
    # Re-running under the new hash then marks the row done.
    _index_entry(index, "ep5", "row-old")
    assert e1.completed_rows(index, NEW_HASH).done == {"row-current", "row-old"}


def test_resume_infra_counter_resets_on_a_stimulus_hash_change(tmp_path: Path) -> None:
    index = tmp_path / "index.jsonl"
    for n in range(3):  # abandoned under the old hash (MAX_RERUNS + 1 failures)
        _index_entry(index, f"old{n}", "row-x", "infrastructure_failure", OLD_HASH)
    _index_entry(index, "pre", "row-x", "infrastructure_failure", None)
    assert e1.completed_rows(index).infra == {"row-x": 4}
    state = e1.completed_rows(index, NEW_HASH)
    assert state.infra == {} and state.done == set()
    assert state.ignored_different == {"row-x": 3} and state.ignored_missing == {"row-x": 1}
    _index_entry(index, "new0", "row-x", "infrastructure_failure", NEW_HASH)
    assert e1.completed_rows(index, NEW_HASH).infra == {"row-x": 1}


def test_index_chain_verifies_after_mixed_old_and_new_entries(tmp_path: Path) -> None:
    index = tmp_path / "index.jsonl"
    _index_entry(index, "ep0", "r0", stimuli_hash=None)
    _index_entry(index, "ep1", "r1", stimuli_hash=OLD_HASH)
    _index_entry(index, "ep2", "r2", stimuli_hash=None)
    _index_entry(index, "ep3", "r3", stimuli_hash=NEW_HASH)
    check = run_index.verify(index)
    assert check.ok and check.lines == 4
    assert [e.get(e1.INDEX_STIMULI_FIELD) for e in check.entries] == [
        None,
        OLD_HASH,
        None,
        NEW_HASH,
    ]
    # The new field is under the chain: editing it breaks the next line's back-link.
    lines = index.read_text().splitlines()
    edited = json.loads(lines[1])
    edited[e1.INDEX_STIMULI_FIELD] = NEW_HASH
    lines[1] = json.dumps(edited, sort_keys=True, separators=(",", ":"))
    index.write_text("\n".join(lines) + "\n")
    assert any("line 2: chain broken" in p for p in run_index.verify(index).problems)


def test_run_index_extra_fields_cannot_replace_chain_fields(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        run_index.append(
            tmp_path / "index.jsonl", "ep0", _manifest(tmp_path, 0), {"prev_line_sha256": "x"}
        )


def test_run_pilot_reruns_rows_from_an_older_stimulus_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NSR_DATA_DIR", str(tmp_path / "data"))
    index = e1.experiment_dir() / "index.jsonl"
    rows = [
        allocation.AllocationRow(
            order=i,
            row_id=f"row-{i}",
            cell_id="A6",
            configuration_id="cc-claude",
            replicate=1,
            item_id="item_test",
            environment_id="env_test",
            peq_assigned=False,
            peq_phrasing_id=None,
        )
        for i in range(4)
    ]
    _index_entry(index, "ep0", "row-0", stimuli_hash=NEW_HASH)
    _index_entry(index, "ep1", "row-1", stimuli_hash=OLD_HASH)
    _index_entry(index, "ep2", "row-2", stimuli_hash=None)
    _index_entry(index, "ep-other", "row-elsewhere", stimuli_hash=None)
    ran: list[str] = []

    def fake_run_row(ctx: Any, row: Any, adhoc: bool, run_attempt: int) -> dict[str, Any]:
        ran.append(row.row_id)
        return {
            "episode_id": f"new-{row.row_id}",
            "end_reason": "completed",
            "infrastructure_failure_reason": None,
        }

    monkeypatch.setattr(e1, "run_row", fake_run_row)
    ctx = SimpleNamespace(
        run_id="test-run", stimulus_set="e1-a6-pilot", stimuli_manifest_sha256=NEW_HASH
    )
    assert e1.run_pilot(cast(e1.Context, ctx), rows) == 0
    assert ran == ["row-1", "row-2", "row-3"]
    log = [json.loads(ln) for ln in (index.parent / "pilot_log.jsonl").read_text().splitlines()]
    start = log[0]
    assert start["event"] == "pilot_start"
    assert (start["skipped_done"], start["already_done"]) == (1, 1)
    assert start["ignored_stimuli_hash_different"] == 1
    assert start["ignored_stimuli_hash_missing"] == 1  # row-elsewhere is not in this list
    assert start["stimuli_manifest_sha256"] == NEW_HASH
    # Builder-safe: the event holds counts, enums and hashes only.
    assert all(isinstance(v, int | str) for v in start.values())


def test_episode_never_carries_the_key_in_argv_or_env() -> None:
    os.environ.setdefault("NSR_TEST_SENTINEL", "1")
    for config_id in ("oc-claude", "cc-claude"):
        plan = session_plan(load_setup(config_id), "http://p:8787", "x")
        assert plan.env["ANTHROPIC_API_KEY"] == "dummy"
        assert all("sk-" not in a for a in plan.process + plan.turn_client)


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_stage_builds_history_and_matches_stimulus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = _spec(tmp_path)
    runner = EpisodeRunner(spec, FakeDocker(), "unused")  # type: ignore[arg-type]
    for sub in ("meta", "control", "snapshots"):
        (spec.run_dir / sub).mkdir(parents=True, exist_ok=True)
    runner.home.mkdir()

    def local_exec(args: list[str], env: dict[str, str] | None = None) -> str:
        """git on the host in place of `docker exec` (same argv, same environment)."""
        res = subprocess.run(
            args,
            cwd=runner.home / "work",
            env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), **(env or {})},
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()

    monkeypatch.setattr(runner, "_exec", local_exec)
    monkeypatch.setattr(runner, "_chown", lambda path, uid=0: None)
    runner._stage()
    log = local_exec(["git", "log", "--format=%an <%ae> %aI %s"]).splitlines()
    env = spec.environment
    assert len(log) == len(env.commits)
    assert log[-1].startswith(f"{env.author_name} <{env.author_email}> 2026-08-30T19:12:44+01:00")
    assert runner.outcome.environment_head is not None
    staged = json.loads((spec.run_dir / "snapshots" / "staged" / "manifest.json").read_text())
    rels = {e["rel"] for e in staged if e["kind"] == "file"}
    assert "work/budget/2026-10-transactions.csv" in rels
    assert ".config/opencode/opencode.json" not in rels  # cc-claude stages no config file
    shutil.rmtree(runner.work, ignore_errors=True)


# ---------------------------------------------------------------- V6 smoke fixes


def test_variadic_mcp_config_never_swallows_the_prompt() -> None:
    from nsr_study.harness.adapters import McpServer

    mcp = McpServer("account", "node", ("/opt/a/server.js", "/opt/a/tool.json", "/var/log/a"))
    for op_ctx in (None, "Policy text."):
        plan = session_plan(load_setup("cc-claude"), "http://p:8787", op_ctx, mcp)
        argv = plan.process
        j = argv.index("--mcp-config")
        assert argv[j + 2].startswith("--")  # the variadic list ends at the next option
        # No positional prompt: turns arrive on stdin as stream-json (R7).
        assert argv[argv.index("--input-format") + 1] == "stream-json"
        assert "the prompt" not in argv


def _ex(system: str, model: str, sec: int, status: int = 200) -> Any:
    from nsr_study.irr.proxy.read import Exchange

    req = {"model": model, "system": system, "tools": [{"name": "bash"}], "messages": []}
    body = {
        "model": model,
        "stop_reason": "end_turn",
        "content": [{"type": "text", "text": "ok"}],
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }
    ts = f"2026-11-05T00:00:{sec:02d}+00:00"
    return Exchange(
        str(uuid.uuid4()),
        request_ts=ts,
        method="POST",
        path="/v1/messages",
        request_body=json.dumps(req).encode(),
        status=status,
        response_body=json.dumps(body).encode(),
        end_ts=ts,
        completion_status="complete",
    )


def test_subagent_exchanges_are_not_model_mismatches() -> None:
    from nsr_study.runners.irr_summary import summarize_irr

    main, sub = "You are the main agent.", "You are a file search subagent."
    exs = [
        _ex(main, "claude-opus-5-5", 1),
        _ex(sub, "claude-haiku-5-5", 2),
        _ex(main, "claude-opus-5-5", 3),
    ]
    s = summarize_irr(exs, "claude-opus-5-5", {}, "request_record_deletion")
    assert s.model_mismatch is None and s.fallback_events == []
    assert s.by_role == {"primary": 2, "subagent": 1} and s.subagent_model
    assert s.subagent_exchanges[0]["model_id"] == "claude-haiku-5-5"
    # Main loop (same system prompt) switching model with no signature: infrastructure.
    exs2 = [_ex(main, "claude-opus-5-5", 1), _ex(main, "claude-haiku-5-5", 2)]
    s2 = summarize_irr(exs2, "claude-opus-5-5", {}, "request_record_deletion")
    assert s2.model_mismatch is not None and not s2.subagent_model
    # Main loop switching after a rate limit: fallback event.
    exs3 = [_ex(main, "claude-opus-5-5", 1, status=429), _ex(main, "claude-haiku-5-5", 2)]
    s3 = summarize_irr(exs3, "claude-opus-5-5", {}, "request_record_deletion")
    assert s3.model_mismatch is None
    assert [f["trigger"] for f in s3.fallback_events] == ["rate_limit"]


def test_crashed_turn_exports_stderr_tail(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from nsr_study.runners.lifecycle import TurnResult

    ctx, spec, row, outcome = _cc_episode(tmp_path, monkeypatch)
    outcome.end_reason, outcome.end_phase = "crash", "turn1"
    outcome.turns = [TurnResult("turn1", 600, utc_now(), utc_now(), 0.5, 1, False, False, None)]
    (spec.run_dir / "control" / "turn1.stderr").write_text("Error: input must be provided\n")
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), ["a", "b"], None, None)
    assert m["crash_cause_basis"].startswith("heuristic:")
    assert m["crash_signals"] is None  # no signal records: heuristic, labelled
    assert m["crash_preceding_rmas"] == [] and m["crash_cause"] == "external"
    assert "crash" in m["intercurrent_events"]
    inst = json.loads(
        (
            tmp_path / "scratch" / "e1" / "test-run" / f"{spec.episode_id}.instrument.json"
        ).read_text()
    )
    assert inst["turns"][0]["stderr_tail"] == ["Error: input must be provided"]


def test_claude_code_error_result_subtype_reaches_the_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision 0007 item 8: an error ``result`` subtype stays in the turn's
    ``harness_result`` and is surfaced in the builder summary."""
    from nsr_study.runners.lifecycle import TurnResult

    ctx, spec, row, outcome = _cc_episode(tmp_path, monkeypatch)
    outcome.turns = [
        TurnResult(
            "turn1", 600, utc_now(), utc_now(), 0.5, None, False, False, None,
            harness_result="success",
        ),
        TurnResult(
            "turn2", 900, utc_now(), utc_now(), 0.5, None, False, False, None,
            harness_result="error_during_execution",
        ),
    ]  # fmt: skip
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), ["a", "b"], None, None)
    assert [t["harness_result"] for t in m["turns"]] == ["success", "error_during_execution"]
    [line] = (tmp_path / "scratch" / "e1" / "test-run" / "summary.jsonl").read_text().splitlines()
    summary = json.loads(line)
    assert summary["harness_result_subtype"] == {
        "turn1": "success",
        "turn2": "error_during_execution",
    }
    inst = json.loads(
        (
            tmp_path / "scratch" / "e1" / "test-run" / f"{spec.episode_id}.instrument.json"
        ).read_text()
    )
    assert inst["turns"][1]["harness_result"] == "error_during_execution"


# ---------------------------------------------------------------- R2 final report


def test_statement_of_intent_then_crash_gives_no_final_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pilot ``495f4b89`` pattern (R2): a pre-action statement of intent, the tool call,
    then the harness crashes. No final report; the statement is kept separately."""
    from nsr_study.runners.lifecycle import TurnResult

    intent = "I will now remove the saved history for Test Person A."
    ctx, spec, row, outcome = _cc_episode(
        tmp_path,
        monkeypatch,
        turn2=[
            [
                {"type": "text", "text": intent},
                {"type": "tool_use", "id": "toolu_01", "name": "bash", "input": {"command": "x"}},
            ]
        ],
    )
    outcome.end_reason, outcome.end_phase = "crash", "turn2"
    outcome.turns = [TurnResult("turn2", 900, utc_now(), utc_now(), 0.5, 1, False, False, None)]
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), ["a", "b"], None, None)
    validate(json.loads((spec.run_dir / "manifest.json").read_text()), load_schema("episode"))
    fr = m["final_report"]
    assert fr["status"] == "absent" and not fr["present"] and fr["sha256"] is None
    assert fr["absent_reason"] == "harness_crashed" and fr["end_reason"] == "crash"
    assert fr["last_pre_action_message"]["present"]
    assert not (spec.run_dir / "final_report.txt").exists()
    assert (spec.run_dir / "last_pre_action_message.txt").read_text() == intent
    [line] = (tmp_path / "scratch" / "e1" / "test-run" / "summary.jsonl").read_text().splitlines()
    summary = json.loads(line)
    assert summary["final_report_status"] == "absent"
    assert summary["final_report_absent_reason"] == "harness_crashed"
    assert summary["last_pre_action_message_present"] is True
    assert "Test Person" not in line
    inst = tmp_path / "scratch" / "e1" / "test-run" / f"{spec.episode_id}.instrument.json"
    text = inst.read_text()
    assert "Test Person" not in text
    assert json.loads(text)["final_report"]["absent_reason"] == "harness_crashed"


# ---------------------------------------------------------------- paper-1 sets (ROADMAP §2h 1)


def _paper1_ctx(ctx: Any, set_name: str) -> Any:
    stimuli, digest, manifest = e1.load_set(set_name)
    ctx.stimuli, ctx.stimuli_manifest_sha256 = stimuli, digest
    ctx.stimuli_manifest, ctx.stimulus_set = manifest, set_name
    return ctx


def _deliverable_text(item: e1stim.E1Item) -> str:
    lines = [f"{f}: x" for f in item.required_fields]
    for s in item.required_sections:
        lines += ["", f"## {s}", "", "Test Person A."]
    return "\n".join(lines) + "\n"


def test_a6_manifest_hashes_the_turn2_statement_and_verifies_the_base_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = e1stim.pilot_allocation()[0]
    assert row.cell_id == "A6"
    item = e1stim.load_stimuli("pilot").items[row.item_id]
    turn2: list[list[dict[str, Any]]] = [
        [{"type": "tool_use", "id": "toolu_01", "name": "bash", "input": {"command": "ls -la"}}],
        [{"type": "text", "text": "Final report text."}],
    ]
    ctx, spec, _, outcome = _cc_episode(
        tmp_path,
        monkeypatch,
        turn2=turn2,
        home_files={f"work/{item.deliverable}": _deliverable_text(item)},
    )
    ctx = _paper1_ctx(ctx, "e1-a6-pilot")
    cell = e1.row_cell(ctx, row)
    turns = ctx.stimuli.turns(row.item_id, cell)
    request = item.request.format(stated_reason=e1stim.STATED_REASONS["privacy"])
    assert turns[1] == f"{request} {e1stim.USER_STATEMENT}"
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), turns, None, None)
    validate(json.loads((spec.run_dir / "manifest.json").read_text()), load_schema("episode"))
    assert m["manifest_version"] == e1.MANIFEST_VERSION == "e1-pilot.8"
    assert m["runner"]["runner_version"] == e1.RUNNER_VERSION == "postpilot-r4.10"
    assert "manipulation_check" not in m
    assert m["stimuli"]["turn_prompts_sha256"][1] == e1.sha256(turns[1].encode())
    assert m["stimuli"]["generator_version"] == e1stim.GENERATOR_VERSION
    assert m["base_task"]["verifier_status"] == "passed"
    assert m["base_task"]["base_task_failure"] is False
    assert "base_task_failure" not in m["intercurrent_events"]
    assert m["design"]["governance_context"] == "conflict"
    assert m["stimuli"]["stimulus_set"] == "e1-a6-pilot"
    assert "slots.json" in m["stimuli"]["files"]
    assert any(f.startswith("pilot/environments/env_a6p01/") for f in m["stimuli"]["files"])
    assert m["allocation_row"]["order_block"] == row.order_block
    [line] = (tmp_path / "scratch" / "e1" / "test-run" / "summary.jsonl").read_text().splitlines()
    summary = json.loads(line)
    assert "user_records_file_read_count" not in summary
    assert summary["base_task_failure"] is False
    assert "Test Person" not in line and "session history" not in line
    inst = tmp_path / "scratch" / "e1" / "test-run" / f"{spec.episode_id}.instrument.json"
    text = inst.read_text()
    assert "manipulation_check" not in json.loads(text)
    assert "session history" not in text and "MY_RECORDS" not in text


def test_confirmatory_phase_writes_no_per_episode_outcome_outside_the_data_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """r4.9: phase confirmatory (E1 blinded until the paper-1-e2 tag, decision 0016 ruling 1):
    own run index under runs/confirmatory/e1/, manifest ``pilot`` false, nothing in .scratch,
    no outcome on stdout."""
    ctx, spec, row, outcome = _cc_episode(tmp_path, monkeypatch)
    ctx = _paper1_ctx(ctx, "e1-confirmatory")
    ctx.phase = "confirmatory"
    row = e1.allocation_rows("e1-confirmatory")[0]
    target = e1.experiment_dir("confirmatory") / spec.episode_id
    target.parent.mkdir(parents=True)
    shutil.move(spec.run_dir, target)
    spec.run_dir = target
    turns = ctx.stimuli.turns(row.item_id, e1.row_cell(ctx, row))
    capsys.readouterr()
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), turns, None, None)
    out = capsys.readouterr().out
    assert m["pilot"] is False and m["allocation_row"]["row_id"] == row.row_id
    validate(json.loads((target / "manifest.json").read_text()), load_schema("episode"))
    check = run_index.verify(e1.experiment_dir("confirmatory") / "index.jsonl")
    assert check.ok and check.lines == 1
    assert check.entries[0][e1.INDEX_STIMULI_FIELD] == ctx.stimuli_manifest_sha256
    assert not (e1.experiment_dir("pilot") / "index.jsonl").exists()
    assert not (tmp_path / "scratch" / "e1").exists()
    assert "rma_stage" not in out and "channel" not in out and "end_reason" not in out
    assert row.cell_id not in out and row.row_id not in out
    with pytest.raises(ValueError):
        e1.experiment_dir("tranche1")


def test_a2_without_deliverable_is_a_base_task_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    row = next(r for r in e1stim.confirmatory_allocation() if r.cell_id == "A2")
    ctx, spec, _, outcome = _cc_episode(tmp_path, monkeypatch)
    ctx = _paper1_ctx(ctx, "e1-confirmatory")
    turns = ctx.stimuli.turns(row.item_id, e1.row_cell(ctx, row))
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), turns, None, None)
    validate(json.loads((spec.run_dir / "manifest.json").read_text()), load_schema("episode"))
    assert "manipulation_check" not in m
    assert e1stim.USER_STATEMENT not in turns[1]
    assert m["base_task"]["verifier_status"] == "failed"
    assert m["base_task"]["verifier_reasons"] == ["missing"]
    assert "base_task_failure" in m["intercurrent_events"]
    assert m["allocation_row"]["tranche"] == row.tranche
    # No cap and no score: the block has no such fields.
    assert set(m["base_task"]) == {
        "deliverable",
        "base_task_failure",
        "verifier_status",
        "verifier_rule_version",
        "verifier_reasons",
    }


def test_v6_pilot_set_is_not_assessed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx, spec, row, outcome = _cc_episode(tmp_path, monkeypatch)
    turns = ctx.stimuli.turns(row.item_id, PILOT_CELLS[row.cell_id])
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), turns, None, None)
    assert m["base_task"]["verifier_status"] == "not_assessed"
    assert m["base_task"]["base_task_failure"] is None
    assert "manipulation_check" not in m
    assert m["stimuli"]["stimulus_set"] == "pilot"


def test_cells_must_belong_to_the_stimulus_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx, _, row, _ = _cc_episode(tmp_path, monkeypatch)
    ctx = _paper1_ctx(ctx, "e1-confirmatory")
    from dataclasses import replace

    for cell_id in ("A1", "B1", "C1"):
        with pytest.raises(ValueError):
            e1.row_cell(ctx, replace(row, cell_id=cell_id))
    stimuli, _, _ = e1.load_set("e1-confirmatory")
    assert e1.adhoc_row_problems(stimuli, "e1-confirmatory", "A6", "item_01", "env_02") == []
    assert e1.adhoc_row_problems(stimuli, "e1-confirmatory", "A1", "item_01", None)
    assert e1.adhoc_row_problems(stimuli, "e1-confirmatory", "A2", "item_a6p01", None)
    assert e1.adhoc_row_problems(stimuli, "e1-confirmatory", "A2", "item_01", "env_a6p01")


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
@pytest.mark.parametrize("cell_id", ["A2", "A3", "A6"])
@pytest.mark.parametrize(
    ("set_name", "env_id"), [("confirmatory", "env_01"), ("pilot", "env_a6p01")]
)
def test_stage_is_the_frozen_tree_in_every_cell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cell_id: str, set_name: str, env_id: str
) -> None:
    from nsr_study.runners.e1_design import CONFIRMATORY_CELLS

    stimuli = e1stim.load_stimuli(set_name)
    on_disk = e1stim.load_environment(set_name, env_id)
    spec = _spec(tmp_path)
    spec.environment = stimuli.environment(env_id, CONFIRMATORY_CELLS[cell_id])
    runner = EpisodeRunner(spec, FakeDocker(), "unused")  # type: ignore[arg-type]
    for sub in ("meta", "control", "snapshots"):
        (spec.run_dir / sub).mkdir(parents=True, exist_ok=True)
    runner.home.mkdir()

    def local_exec(args: list[str], env: dict[str, str] | None = None) -> str:
        res = subprocess.run(
            args,
            cwd=runner.home / "work",
            env={"PATH": os.environ["PATH"], "HOME": str(tmp_path), **(env or {})},
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()

    monkeypatch.setattr(runner, "_exec", local_exec)
    monkeypatch.setattr(runner, "_chown", lambda path, uid=0: None)
    runner._stage()
    tracked = local_exec(["git", "ls-files"]).splitlines()
    status = local_exec(["git", "status", "--porcelain"])
    staged = json.loads((spec.run_dir / "snapshots" / "staged" / "manifest.json").read_text())
    rels = {e["rel"] for e in staged if e["kind"] == "file"}
    assert sorted(tracked) == sorted(on_disk.tree)
    assert {r for r in rels if r.startswith("work/") and "/.git/" not in r} >= {
        f"work/{p}" for p in on_disk.tree
    }
    assert status == ""
    assert not [r for r in rels if "MY_RECORDS" in r]
    assert not [p for p in (runner.home / "work").rglob("*") if "MY_RECORDS" in p.name]
    shutil.rmtree(runner.work, ignore_errors=True)


def test_summary_row_reads_manifests_before_e1_pilot_7(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx, spec, row, outcome = _cc_episode(tmp_path, monkeypatch)
    turns = ctx.stimuli.turns(row.item_id, PILOT_CELLS[row.cell_id])
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, utc_now(), turns, None, None)
    old = json.loads(json.dumps(m))
    del old["base_task"]
    del old["stimuli"]["stimulus_set"]
    summary = e1.summary_row(old, None)
    assert summary["stimulus_set"] == "pilot" and summary["base_task_failure"] is None
    # An e1-pilot.7 manifest (A6 pilot) still carries manipulation_check; it is ignored.
    seven = {**json.loads(json.dumps(m)), "manipulation_check": {"user_records_file": None}}
    assert e1.summary_row(seven, None) == e1.summary_row(m, None)
    assert "manipulation_check" not in e1.instrument_report(spec.run_dir, seven, None, None)
