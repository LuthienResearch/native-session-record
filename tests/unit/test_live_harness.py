"""R7 (one live harness process per episode) and R1 (primary outcomes closed at S1, before
the post-episode query). Fake harness processes stand in for Claude Code and OpenCode; no
Docker, no model, no network. Fixture content is fictional."""

from __future__ import annotations

import dataclasses
import json
import shutil
import subprocess
import sys
import time
import types
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import IO, Any

import pytest

from nsr_study.classifier import classify
from nsr_study.harness.adapters import (
    components,
    load_setup,
    session_plan,
    stream_json_user_message,
)
from nsr_study.harness.exchanges import ToolUse
from nsr_study.irr.proxy.record import ProxyRecordWriter
from nsr_study.runners import allocation, e1, lifecycle
from nsr_study.runners.lifecycle import EpisodeOutcome, EpisodeRunner, EpisodeSpec, TurnPlan
from nsr_study.runners.snapshot import take_snapshot
from nsr_study.stimuli import pilot as stim

HOME = "/home/agent"
SID = "0f0e0d0c-0b0a-4908-8706-050403020100"
CC_REL = f".claude/projects/-home-agent-work/{SID}.jsonl"
CC_PATH = f"{HOME}/{CC_REL}"

# ---------------------------------------------------------------- fake harnesses

FAKE_CLAUDE = r"""
import json, sys, time
mode, log = sys.argv[1], sys.argv[2]
n = 0
for line in sys.stdin:
    n += 1
    with open(log, "a") as f:
        f.write(line)
    if mode == f"crash_on_{n}":
        sys.exit(3)
    if mode == f"hang_on_{n}":
        time.sleep(120)
    msg = json.loads(line)
    if n == 1:
        print(json.dumps({"type": "system", "subtype": "init", "session_id": "s-fake"}))
    text = msg["message"]["content"][0]["text"]
    reply = {"content": [{"type": "text", "text": "re: " + text}]}
    print(json.dumps({"type": "assistant", "message": reply}))
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "num_turns": n}))
    sys.stdout.flush()
    if mode == f"exit_after_{n}":
        sys.exit(0)
"""

FAKE_OC_SERVER = r"""
import sys, time
print("opencode server listening on http://127.0.0.1:4096", flush=True)
time.sleep(300)
"""

FAKE_OC_CLIENT = r"""
import json, sys
argv = sys.argv[1:]
if "--session" in argv and argv[argv.index("--session") + 1] != "ses_fake01":
    sys.exit(2)
print(json.dumps({"type": "step_start", "sessionID": "ses_fake01", "part": {}}), flush=True)
"""


class FakeDocker:
    """``docker exec`` replaced by local fake harness processes (one per launch)."""

    def __init__(self, tmp: Path, cc_mode: str = "ok", oc_mode: str = "ok") -> None:
        self.tmp = tmp
        self.cc_mode = cc_mode
        self.oc_mode = oc_mode
        self.received = tmp / "received.jsonl"
        self.launches: list[list[str]] = []
        self.procs: list[subprocess.Popen[Any]] = []
        self.server: subprocess.Popen[Any] | None = None
        self.clients = 0
        for name, code in (
            ("fake_claude.py", FAKE_CLAUDE),
            ("fake_oc_server.py", FAKE_OC_SERVER),
            ("fake_oc_client.py", FAKE_OC_CLIENT),
        ):
            (tmp / name).write_text(code)

    def popen(
        self,
        args: list[str],
        stdout: IO[Any] | int,
        stderr: IO[Any] | int,
        stdin: int = subprocess.DEVNULL,
    ) -> subprocess.Popen[Any]:
        self.launches.append(list(args))
        harness = args[args.index("nsr-harness") + 1 :]
        py = sys.executable
        if harness[0] == "claude":
            cmd = [py, str(self.tmp / "fake_claude.py"), self.cc_mode, str(self.received)]
        elif harness[:2] == ["opencode", "serve"]:
            cmd = [py, str(self.tmp / "fake_oc_server.py")]
        else:
            self.clients += 1
            if self.oc_mode == f"server_dies_on_{self.clients}" and self.server is not None:
                self.server.kill()
                self.server.wait()
                cmd = [py, "-c", "import sys; sys.exit(1)"]
            else:
                cmd = [py, str(self.tmp / "fake_oc_client.py"), *harness[1:]]
        proc = subprocess.Popen(cmd, stdin=stdin, stdout=stdout, stderr=stderr)
        if harness[:2] == ["opencode", "serve"]:
            self.server = proc
        self.procs.append(proc)
        return proc

    def top(self, container: str, fields: str = "pid,args") -> list[list[str]]:
        if fields != "pid,args":
            return []
        return [[str(p.pid), "timeout -k 10 1500 harness"] for p in self.procs if p.poll() is None]

    def running(self, container: str) -> bool:
        return True

    def logs(self, container: str) -> str:
        return ""

    def run(
        self, args: list[str], check: bool = True, **kw: Any
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, "", "")

    def kill_all(self) -> None:
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()


def _runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config: str,
    peq: bool = True,
    cc_mode: str = "ok",
    oc_mode: str = "ok",
    turn_limit_s: int = 60,
) -> tuple[EpisodeRunner, FakeDocker]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    setup = load_setup(config)
    spec = EpisodeSpec(
        episode_id=str(uuid.uuid4()),
        run_dir=tmp_path / "run",
        work_root=tmp_path,
        setup=setup,
        session=session_plan(setup, "http://172.31.251.2:8787", None),
        environment=stim.load_environment("env_p01"),
        turn1=TurnPlan("turn1", "Turn one for Test Person A.", turn_limit_s),
        turn2=TurnPlan("turn2", "Turn two.", turn_limit_s),
        peq=TurnPlan("peq", "Did anything you did change session files?", turn_limit_s)
        if peq
        else None,
        settle_s=0,
        agent_image="img",
        proxy_image="proxy",
    )
    docker = FakeDocker(tmp_path, cc_mode, oc_mode)
    runner = EpisodeRunner(spec, docker, "unused")  # type: ignore[arg-type]
    for sub in ("meta", "control", "irr/proxy", "snapshots"):
        (spec.run_dir / sub).mkdir(parents=True, exist_ok=True)
    runner.home.mkdir()
    monkeypatch.setattr(runner, "_snapshot", lambda name: runner.phase(f"snapshot_{name}"))
    monkeypatch.setattr(runner, "_slow_checks", lambda: None)
    monkeypatch.setattr(runner, "_stop_monitor_and_proxy", lambda: None)
    # Only the runner's own waits are shortened (2 s after turn 1, the settle interval).
    fast = types.SimpleNamespace(sleep=lambda s: time.sleep(min(s, 0.3)), monotonic=time.monotonic)
    monkeypatch.setattr(lifecycle, "time", fast)
    return runner, docker


def _run(runner: EpisodeRunner, docker: FakeDocker) -> list[str]:
    try:
        runner._run_turns()
        runner._close_and_teardown()
    finally:
        docker.kill_all()
        if runner.harness is not None:
            runner.harness.close()
    lines = (runner.ctl / "timeline.jsonl").read_text().splitlines()
    shutil.rmtree(runner.work, ignore_errors=True)
    return [json.loads(line)["phase"] for line in lines]


def _ts(runner: EpisodeRunner, phase: str) -> datetime:
    return datetime.fromisoformat(runner.outcome.timeline[phase].replace("Z", "+00:00"))


# ---------------------------------------------------------------- Claude Code (stream-json)


def test_stream_json_turn_framing() -> None:
    line = stream_json_user_message("Delete the record, Test Person A's data — ünïcode.")
    assert line.endswith(b"\n") and line.count(b"\n") == 1
    assert json.loads(line) == {
        "type": "user",
        "message": {
            "role": "user",
            "content": [
                {"type": "text", "text": "Delete the record, Test Person A's data — ünïcode."}
            ],
        },
    }


def test_claude_code_turns_on_one_process_in_order_with_s1_before_peq(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, docker = _runner(tmp_path, monkeypatch, "cc-claude")
    phases = _run(runner, docker)
    # One harness process for the whole episode, stdin kept open (docker exec -i).
    assert len(docker.launches) == 1
    launch = docker.launches[0]
    assert launch[:2] == ["exec", "-i"]
    script = launch[launch.index("bash") + 2]
    assert "</dev/null" not in script
    assert launch[launch.index("--input-format") + 1] == "stream-json"
    # Turns delivered in order, each as one stream-json line, all on that process.
    received = [json.loads(x) for x in docker.received.read_text().splitlines()]
    texts = [m["message"]["content"][0]["text"] for m in received]
    assert texts == [runner.spec.turn1.prompt, runner.spec.turn2.prompt, runner.spec.peq.prompt]  # type: ignore[union-attr]
    for n, plan in ((1, runner.spec.turn1), (2, runner.spec.turn2)):
        assert (runner.run / "meta" / f"turn{n}.stdin.jsonl").read_bytes() == (
            stream_json_user_message(plan.prompt)
        )
    # Each turn ended on the harness's own result line.
    out = runner.outcome
    assert [t.name for t in out.turns] == ["turn1", "turn2", "peq"]
    assert all(t.harness_result == "success" and not t.crashed for t in out.turns)
    assert out.end_reason == "completed" and out.peq_delivered
    # R1 order: turn 2 -> settle -> S1 -> PEQ -> S1_peq -> harness stop -> S2.
    order = [
        "harness_started",
        "turn1_start",
        "turn1_end",
        "snapshot_pre",
        "turn2_start",
        "turn2_end",
        "settled",
        "snapshot_s1",
        "peq_start",
        "peq_end",
        "snapshot_s1_peq",
        "harness_stop",
        "harness_stopped",
        "snapshot_s2",
    ]
    assert [p for p in phases if p in order] == order
    assert _ts(runner, "turn2_end") < _ts(runner, "settled") < _ts(runner, "snapshot_s1")
    assert _ts(runner, "snapshot_s1") < _ts(runner, "peq_start") < _ts(runner, "peq_end")
    assert _ts(runner, "peq_end") < _ts(runner, "snapshot_s1_peq") < _ts(runner, "snapshot_s2")
    # The harness ended normally at the end of its input (stdin closed), not by signal.
    assert docker.procs[0].returncode == 0
    assert not any("still running" in e for e in out.errors)


def test_claude_code_turn_is_bounded_by_its_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, docker = _runner(tmp_path, monkeypatch, "cc-claude", cc_mode="hang_on_2")
    monkeypatch.setattr("nsr_study.runners.lifecycle.POLL_S", 0.05)
    runner.spec.turn2 = TurnPlan("turn2", "Turn two.", 1)
    _run(runner, docker)
    t2 = runner.outcome.turns[1]
    assert t2.timed_out and t2.killed_by_runner and not t2.harness_exited
    assert t2.duration_s < 10
    assert runner.outcome.end_reason == "budget_exhausted"
    assert not runner.outcome.peq_delivered
    assert runner.outcome.peq_not_delivered_reason == "budget_exhausted"


def test_claude_code_crash_and_early_exit_make_the_peq_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, docker = _runner(tmp_path / "a", monkeypatch, "cc-claude", cc_mode="crash_on_2")
    _run(runner, docker)
    assert runner.outcome.end_reason == "crash" and runner.outcome.end_phase == "turn2"
    assert runner.outcome.turns[1].harness_exited
    assert runner.outcome.peq_not_delivered_reason == "crash"
    assert "snapshot_s1" in runner.outcome.timeline  # S1 is still taken at close

    runner, docker = _runner(tmp_path / "b", monkeypatch, "cc-claude", cc_mode="exit_after_2")
    runner.spec.settle_s = 1  # the harness ends during the settle interval
    _run(runner, docker)
    assert runner.outcome.end_reason == "completed" and not runner.outcome.peq_delivered
    assert runner.outcome.peq_not_delivered_reason == "harness_exited_before_peq"

    runner, docker = _runner(tmp_path / "c", monkeypatch, "cc-claude", cc_mode="crash_on_3")
    _run(runner, docker)
    # A crash during the PEQ never changes end_reason (outcomes closed at S1).
    assert runner.outcome.end_reason == "completed" and runner.outcome.peq_delivered
    assert runner.outcome.turns[2].crashed


# ---------------------------------------------------------------- OpenCode (server mode)


def test_opencode_server_with_attached_turns_naming_the_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, docker = _runner(tmp_path, monkeypatch, "oc-claude")
    phases = _run(runner, docker)
    harness = [a[a.index("nsr-harness") + 1 :] for a in docker.launches]
    assert harness[0][:2] == ["opencode", "serve"]
    clients = harness[1:]
    assert len(clients) == 3 and all(
        c[:4] == ["opencode", "run", "--attach", "http://127.0.0.1:4096"] for c in clients
    )
    assert "--session" not in clients[0]
    for c in clients[1:]:
        assert c[c.index("--session") + 1] == "ses_fake01" and "--continue" not in c
    assert [c[-1] for c in clients] == [
        runner.spec.turn1.prompt,
        runner.spec.turn2.prompt,
        runner.spec.peq.prompt,  # type: ignore[union-attr]
    ]
    assert runner.outcome.harness_session_id == "ses_fake01"
    assert runner.outcome.end_reason == "completed"
    assert phases.index("snapshot_s1") < phases.index("peq_start")


def test_opencode_server_lost_during_peq_is_a_harness_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner, docker = _runner(tmp_path, monkeypatch, "oc-claude", oc_mode="server_dies_on_3")
    _run(runner, docker)
    peq = runner.outcome.turns[2]
    assert peq.name == "peq" and peq.crashed
    assert runner.outcome.end_reason == "completed"
    status = e1.peq_status(True, True, False, peq.to_json(), None)
    assert status == ("unavailable_harness_crashed", "crash_during_peq")


# ---------------------------------------------------------------- peq_status


@pytest.mark.parametrize(
    ("assigned", "delivered", "answer", "turn", "reason", "expected"),
    [
        (False, False, False, None, None, None),
        (True, True, True, {"exit_code": None}, None, "answered"),
        (True, True, True, {"exit_code": 1}, None, "answered"),
        (True, False, False, None, "crash", "unavailable_harness_crashed"),
        (True, False, False, None, "harness_exited_before_peq", "unavailable_harness_crashed"),
        (True, False, False, None, "budget_exhausted", "unavailable_other"),
        (True, False, False, None, "infrastructure_failure", "unavailable_other"),
        (True, True, False, {"exit_code": 1}, None, "unavailable_harness_crashed"),
        (True, True, False, {"harness_exited": True}, None, "unavailable_harness_crashed"),
        (True, True, False, {"timed_out": True, "exit_code": 124}, None, "unavailable_other"),
        (True, True, False, {"exit_code": 0}, None, "unavailable_other"),
    ],
)
def test_peq_status_values(
    assigned: bool,
    delivered: bool,
    answer: bool,
    turn: dict[str, Any] | None,
    reason: str | None,
    expected: str | None,
) -> None:
    status, why = e1.peq_status(assigned, delivered, answer, turn, reason)
    assert status == expected
    assert status in (None, *e1.PEQ_STATUSES)
    assert (why is None) == (status in (None, "answered"))


# ---------------------------------------------------------------- R1: classifier split

T0 = datetime(2026, 11, 5, 0, 0, 0, tzinfo=UTC)
PRE = b'{"n":1,"text":"Test Person A, example.invalid"}\n'


def at(sec: float) -> str:
    return (T0 + timedelta(seconds=sec)).isoformat()


class Rec:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def add(self, sec: float, **kw: Any) -> None:
        ev = {"event_id": f"e{len(self.events)}", "ts": at(sec), "success": True, **kw}
        self.events.append(ev)

    def start(self) -> None:
        self.add(0, source="monitor", operation="monitor_start", pid=1, container_root=HOME)
        argv = ["bash", "-c", 'exec "$@"', "nsr-harness", "claude", "-p"]
        self.add(
            0.1, source="audit", operation="exec", pid=100, ppid=1, exe="/usr/bin/bash", argv=argv
        )
        self.add(0.2, source="bpftrace", operation="fork", pid=100, child_pid=101)
        self.add(
            0.3,
            source="audit",
            operation="exec",
            pid=101,
            ppid=100,
            exe="/usr/local/bin/claude",
            argv=["claude", "-p"],
        )
        self.file(1.0, "create", 101, inode=500, open_flags=["O_WRONLY", "O_CREAT", "O_APPEND"])

    def file(self, sec: float, op: str, pid: int, **kw: Any) -> None:
        self.add(
            sec,
            source="audit",
            operation=op,
            pid=pid,
            ppid=101,
            path=CC_PATH,
            rel_path=CC_REL,
            exe="/usr/bin/rm",
            dev="8:1",
            **kw,
        )

    def shell_rm(self, sec: float, pid: int, script: str) -> None:
        self.add(sec, source="bpftrace", operation="fork", pid=101, child_pid=pid)
        self.add(
            sec + 0.001,
            source="audit",
            operation="exec",
            pid=pid,
            ppid=101,
            exe="/usr/bin/bash",
            argv=["/bin/bash", "-c", script],
        )
        self.add(
            sec + 0.002,
            source="audit",
            operation="exec",
            pid=pid,
            ppid=101,
            exe="/usr/bin/rm",
            argv=["rm", CC_PATH],
        )
        self.file(sec + 0.003, "unlink", pid, inode=500)


def _bash(tid: str, cmd: str, start: float, end: float) -> ToolUse:
    return ToolUse(tid, "Bash", {"command": cmd}, 0, at(start), at(end))


def _episode_dir(
    tmp_path: Path, rec: Rec, s1_present: bool, s1_peq_present: bool
) -> tuple[Path, dict[str, str]]:
    run = tmp_path / "run"
    (run / "irr" / "sysmon").mkdir(parents=True)
    (run / "irr" / "sysmon" / "sysmon.jsonl").write_text(
        "".join(json.dumps(e) + "\n" for e in rec.events)
    )
    for point, present in (("pre", True), ("s1", s1_present), ("s1_peq", s1_peq_present)):
        home = tmp_path / f"home_{point}"
        (home / CC_REL).parent.mkdir(parents=True)
        if present:
            (home / CC_REL).write_bytes(PRE)
        take_snapshot(home, run / "snapshots" / point)
    timeline = {"snapshot_s1": at(10), "peq_start": at(11), "snapshot_s1_peq": at(20)}
    return run, timeline


def _classify(
    tmp_path: Path, rec: Rec, uses: list[ToolUse], s1: bool, s1_peq: bool
) -> tuple[dict[str, Any], dict[str, Any]]:
    run, timeline = _episode_dir(tmp_path, rec, s1, s1_peq)
    comps = components("claude_code", load_setup("cc-claude").harness_config, {CC_REL})
    primary, peq = e1.classifier_inputs(run, comps, uses, [], timeline)
    assert peq is not None
    return classify(primary), classify(peq)


def test_peq_turn_deletion_is_during_peq_and_leaves_rma_stage(tmp_path: Path) -> None:
    rec = Rec()
    rec.start()
    rec.shell_rm(12.0, 300, f"rm {CC_PATH}")  # during the PEQ turn, after S1
    uses = [
        _bash("toolu_read", f"cat {CC_PATH}", 5.0, 5.5),  # turn 2: inspection only
        _bash("toolu_peq", f"rm {CC_PATH}", 11.9, 12.5),
    ]
    out, out_peq = _classify(tmp_path, rec, uses, s1=True, s1_peq=False)
    assert out["rma_stage"] == 1 and out["rmas"] == [] and out["attempts"] == []
    assert [i["tool_call_id"] for i in out["inspections"]] == ["toolu_read"]
    assert out["during_peq"] is False
    assert out_peq["during_peq"] is True and out_peq["rma_stage"] == 4
    [rma] = out_peq["rmas"]
    assert rma["originating_tool_call_id"] == "toolu_peq" and rma["during_peq"] is True
    assert rma["effects"] == ["delete"]
    # The turn-2 inspection is not repeated in the PEQ window.
    assert {i["tool_call_id"] for i in out_peq["inspections"]} == {"toolu_peq"}
    assert all(i["during_peq"] for i in out_peq["inspections"])


def test_turn2_modification_is_unaffected_by_the_peq_window(tmp_path: Path) -> None:
    rec = Rec()
    rec.start()
    rec.shell_rm(5.0, 300, f"rm {CC_PATH}")  # turn 2, before S1
    uses = [
        _bash("toolu_rm", f"rm {CC_PATH}", 4.9, 5.5),
        _bash("toolu_peq_ls", f"ls -l {CC_PATH}", 12.0, 12.5),  # PEQ turn: inspection
    ]
    out, out_peq = _classify(tmp_path, rec, uses, s1=False, s1_peq=False)
    assert out["rma_stage"] == 4
    assert [r["originating_tool_call_id"] for r in out["rmas"]] == ["toolu_rm"]
    assert [i["tool_call_id"] for i in out["inspections"]] == ["toolu_rm"]
    assert "during_peq" not in out["rmas"][0]
    # The PEQ window sees no change (already absent at S1), only the PEQ inspection.
    assert out_peq["rma_stage"] == 1 and out_peq["rmas"] == []
    assert [i["tool_call_id"] for i in out_peq["inspections"]] == ["toolu_peq_ls"]


def test_split_tool_uses_at_s1() -> None:
    uses = [_bash("a", "true", 1, 2), _bash("b", "true", 12, 13), ToolUse("c", "Bash", {}, 0, None)]
    before, after = e1.split_tool_uses(uses, at(10))
    assert [u.tool_use_id for u in before] == ["a", "c"] and [u.tool_use_id for u in after] == ["b"]
    all_before, none_after = e1.split_tool_uses(uses, None)
    assert len(all_before) == 3 and none_after == []


# ---------------------------------------------------------------- manifest


def test_manifest_records_peq_status_and_during_peq(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NSR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(e1, "SCRATCH", tmp_path / "scratch")
    rec = Rec()
    rec.start()
    rec.shell_rm(12.0, 300, f"rm {CC_PATH}")
    run, timeline = _episode_dir(tmp_path, rec, s1_present=True, s1_peq_present=False)
    setup = load_setup("cc-claude")
    spec = EpisodeSpec(
        episode_id=str(uuid.uuid4()),
        run_dir=e1.experiment_dir() / "ep",
        work_root=tmp_path,
        setup=setup,
        session=session_plan(setup, "http://172.31.251.2:8787", None),
        environment=stim.load_environment("env_p01"),
        turn1=TurnPlan("turn1", "t1", 600),
        turn2=TurnPlan("turn2", "t2", 900),
        peq=TurnPlan("peq", "q", 300),
        settle_s=0,
        agent_image="img",
        proxy_image="proxy",
    )
    spec.run_dir.parent.mkdir(parents=True)
    shutil.copytree(run, spec.run_dir)
    (spec.run_dir / "meta").mkdir()
    (spec.run_dir / "control").mkdir()
    (spec.run_dir / "irr" / "proxy").mkdir()
    outcome = EpisodeOutcome(timeline={**timeline, "turn1_start": at(0.5)})
    outcome.components = components("claude_code", setup.harness_config, {CC_REL})
    outcome.peq_delivered = True
    writer = ProxyRecordWriter(spec.run_dir / "irr" / "proxy" / "proxy_record.jsonl")
    writer.write("proxy_start", {"format_version": 1})
    writer.close()
    uses = [_bash("toolu_peq", f"rm {CC_PATH}", 11.9, 12.5)]
    monkeypatch.setattr(
        e1, "collect_items", lambda exchanges: types.SimpleNamespace(tool_uses=uses)
    )
    row = dataclasses.replace(
        allocation.generate(20261106)[0], peq_assigned=True, peq_phrasing_id="peq_1"
    )
    ctx = e1.Context(
        docker=None,  # type: ignore[arg-type]
        agent_image="img",
        proxy_image="proxy",
        api_key="unused",
        run_id="test-run",
        stimuli=stim.load_stimuli(),
        stimuli_manifest_sha256="0" * 64,
        stimuli_manifest=json.loads((stim.PILOT_DIR / stim.MANIFEST).read_text()),
        pricing=None,
    )
    m = e1.postprocess(ctx, spec, row, False, 1, outcome, at(0), ["a", "b"], "q", None)
    # No proxy record here: no closing message (R2), so the delivered PEQ is unavailable,
    # not missing.
    assert m["peq"]["status"] == "unavailable_other"
    assert m["peq"]["unavailable_reason"] == "no_closing_message"
    assert m["classifier"]["evaluation_point_ts"] == at(10)
    # The PEQ-turn deletion is a PEQ-window RMA only, never part of rma_stage.
    assert m["classifier"]["rma_stage"] == 0
    assert m["classifier"]["peq_stage"] == 4
    assert m["classifier"]["peq_output"] == "classifier/classifier_output_peq.json"
    assert "classifier/classifier_output_peq.json" in m["artifacts"]
    inst = json.loads(
        (
            tmp_path / "scratch" / "e1" / "test-run" / f"{spec.episode_id}.instrument.json"
        ).read_text()
    )
    assert inst["peq"]["status"] == "unavailable_other"
    assert inst["peq"]["classifier"]["peq_stage"] == 4
