"""Parallel monitors (decision 0002 revision 5): two episodes' events interleaved on one
host, each monitor scoped to its container's cgroup. Runs without root: hand-written
audit lines and bpftrace output with fictional PIDs, inodes and paths (not captures).

The audit filter stops at the first matching rule, so every subject-UID exec/exit in this
fixture carries episode B's key (B's rules were loaded last and are prepended), whichever
container it came from. File events carry the key of the episode whose home they touch.
Each monitor's bpftrace only reports its own cgroup (the kernel filter), so each sees
only its own ``member``/``fork``/``exit`` lines.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from nsr_study.classifier import EpisodeInput, Snapshot, classify
from nsr_study.irr.sysmon import audit, host
from nsr_study.irr.sysmon.host import Monitor, MonitorConfig
from nsr_study.irr.sysmon.record import SysmonRecordWriter, read_events

KEY_A = "nsr_sysmon_p_e2_a"
KEY_B = "nsr_sysmon_p_e2_b"
HOME_A = "/srv/example/homeA"
HOME_B = "/srv/example/homeB"
NSR_REL = ".claude/projects/-home-agent-work/0e2d0000-0000-4000-8000-00000000d2d2.jsonl"
SEC = 1793000000
WALL_OFFSET = SEC * 1_000_000_000 - 1_000_000_000  # mono 1 s == wall SEC
START = "2026-10-26T07:33:19.000000+00:00"  # just before the fixture's events (SEC)


def _sc(serial: int, ms: int, nr: int, pid: int, ppid: int, key: str, items: int, **kw: Any) -> str:
    comm = kw.get("comm", "bash")
    return (
        f"type=SYSCALL msg=audit({SEC}.{ms:03d}:{serial}): arch=c000003e syscall={nr} "
        f"success=yes exit={kw.get('exit', 0)} a0=0 a1=0 a2=0 a3=0 items={items} ppid={ppid} "
        f'pid={pid} auid=4294967295 uid=10001 gid=10001 euid=10001 comm="{comm}" '
        f'exe="/usr/bin/{comm}" key="{key}"'
    )


def exec_event(serial: int, ms: int, pid: int, ppid: int, key: str, argv: list[str]) -> str:
    args = " ".join(f'a{i}="{a}"' for i, a in enumerate(argv))
    m = f"({SEC}.{ms:03d}:{serial})"
    return "\n".join(
        [
            _sc(serial, ms, 59, pid, ppid, key, 1),
            f"type=EXECVE msg=audit{m}: argc={len(argv)} {args}",
            f'type=CWD msg=audit{m}: cwd="/home/agent"',
            f'type=PATH msg=audit{m}: item=0 name="/usr/bin/bash" inode=1300 dev=00:2a '
            "mode=0100755 ouid=0 ogid=0 rdev=00:00 nametype=NORMAL",
            f"type=EOE msg=audit{m}: ",
        ]
    )


def exit_event(serial: int, ms: int, pid: int, ppid: int, key: str) -> str:
    m = f"({SEC}.{ms:03d}:{serial})"
    return "\n".join([_sc(serial, ms, 231, pid, ppid, key, 0), f"type=EOE msg=audit{m}: "])


def unlink_event(serial: int, ms: int, pid: int, ppid: int, key: str, home: str) -> str:
    m = f"({SEC}.{ms:03d}:{serial})"
    return "\n".join(
        [
            _sc(serial, ms, 87, pid, ppid, key, 2, comm="rm"),
            f'type=CWD msg=audit{m}: cwd="/home/agent"',
            f'type=PATH msg=audit{m}: item=0 name="{home}/.claude/projects/-home-agent-work/" '
            "inode=500 dev=fd:01 mode=040700 ouid=10001 ogid=10001 rdev=00:00 nametype=PARENT",
            f'type=PATH msg=audit{m}: item=1 name="{home}/{NSR_REL}" inode=700 dev=fd:01 '
            "mode=0100600 ouid=10001 ogid=10001 rdev=00:00 nametype=DELETE",
            f"type=EOE msg=audit{m}: ",
        ]
    )


def harness(pid: int) -> list[str]:
    return ["bash", "-c", 'exec "$@"', "nsr-harness", "python3", "-I"]


def tool(tid: str) -> list[str]:
    return ["sh", "-c", f"rm -f /home/agent/{NSR_REL}", f"nsr-tc-{tid}"]


# The shared audit log, in log order. Episode A: harness 5100, tool shell 5200 (tool call
# tA). Episode B: harness 6100, tool shell 6200 (tool call tB). Process events carry key B.
AUDIT_LOG = "\n".join(
    [
        exec_event(300, 100, 5100, 5000, KEY_B, harness(5100)),
        exec_event(301, 110, 6100, 6000, KEY_B, harness(6100)),
        exec_event(302, 200, 5200, 5100, KEY_B, tool("tA")),
        exec_event(303, 205, 6200, 6100, KEY_B, tool("tB")),
        unlink_event(304, 210, 5200, 5100, KEY_A, HOME_A),
        unlink_event(305, 215, 6200, 6100, KEY_B, HOME_B),
        exit_event(306, 220, 5200, 5100, KEY_B),
        exit_event(307, 225, 6200, 6100, KEY_B),
    ]
)


def bpf(op: str, ms: int, pid: int, ppid: int, value: int = 0, comm: str = "bash") -> str:
    mono = 1_000_000_000 + ms * 1_000_000
    return f"NSRSYSMON\t{op}\t{mono}\t{pid}\t{pid}\t{ppid}\t10001\t0\t0\t-1\t{value}\t{comm}"


BPF = {
    KEY_A: [
        bpf("member", 100, 5100, 5000),
        bpf("fork", 195, 5100, 5000, 5200),
        bpf("member", 200, 5200, 5100),
        bpf("exit", 220, 5200, 5100),
    ],
    KEY_B: [
        bpf("member", 110, 6100, 6000),
        bpf("fork", 196, 6100, 6000, 6200),
        bpf("member", 205, 6200, 6100),
        bpf("exit", 225, 6200, 6100),
    ],
}


class FakeTime:
    def __init__(self) -> None:
        self.mono = 1.0

    def time_ns(self) -> int:
        return WALL_OFFSET + int(self.mono * 1e9)

    def monotonic_ns(self) -> int:
        return int(self.mono * 1e9)

    def monotonic(self) -> float:
        return self.mono

    def sleep(self, s: float) -> None:
        self.mono += s


def monitor(tmp_path: Path, key: str, home: str) -> Monitor:
    cfg = MonitorConfig(
        watch_dir=Path(home), out=tmp_path / f"{key}.jsonl", key=key, exe_from_proc=False
    )
    mon = Monitor(cfg)
    mon.writer = SysmonRecordWriter(cfg.out)
    mon.watch_dev = "253:1"
    start = mon.norm.monitor_event(
        "monitor_start", watch_dir=home, container_root="/home/agent", ts=f"{START}"
    )
    mon._emit(start)
    return mon


def close(mon: Monitor) -> None:
    assert mon.writer is not None
    mon.writer.close()


def feed_audit(mon: Monitor, text: str) -> None:
    for line in text.splitlines():
        rec = audit.parse_line(line)
        if rec is not None:
            for aev in mon.assembler.feed(rec, 0.0):
                mon._handle_audit(aev)


@pytest.fixture
def fake_time(monkeypatch: pytest.MonkeyPatch) -> FakeTime:
    ft = FakeTime()
    monkeypatch.setattr(host, "time", ft)
    return ft


@pytest.mark.parametrize("bpf_first", [True, False])
def test_two_scoped_monitors_record_only_their_own_episode(
    tmp_path: Path, fake_time: FakeTime, bpf_first: bool
) -> None:
    """Whichever source arrives first, each record holds only its own episode's tasks;
    audit process events of not-yet-known PIDs are held, then kept or dropped."""
    mons = {KEY_A: monitor(tmp_path, KEY_A, HOME_A), KEY_B: monitor(tmp_path, KEY_B, HOME_B)}
    for key, mon in mons.items():
        assert mon.scope is not None and mon.norm.shared_process_prefix == "nsr_sysmon_p_"
        if bpf_first:
            for line in BPF[key]:
                mon._handle_bpf_line(line)
            feed_audit(mon, AUDIT_LOG)
        else:
            feed_audit(mon, AUDIT_LOG)  # bpftrace lags: own events are held
            assert mon.scope.held
            for line in BPF[key]:
                mon._handle_bpf_line(line)
            mon._release_scoped(fake_time.monotonic())
        mon._release_scoped(fake_time.monotonic(), final=True)  # as at a sync barrier
        assert mon.scope.held == []
        close(mon)
    own = {KEY_A: {5100, 5200}, KEY_B: {6100, 6200}}
    for key, mon in mons.items():
        events = read_events(mon.cfg.out).events
        pids = {e["pid"] for e in events if e["source"] in ("audit", "bpftrace")}
        assert all(e["pid"] in own[key] for e in events if e["source"] == "bpftrace")
        assert pids == own[key], key
        audit_ops = sorted((e["operation"], e["pid"]) for e in events if e["source"] == "audit")
        a, b = sorted(own[key])
        assert audit_ops == [("exec", a), ("exec", b), ("exit", b), ("unlink", b)]
        assert not any(e["operation"] == "member" for e in events)
        # The other episode's exec, exec, exit; its unlink carries its own key and never
        # reaches this monitor's normalizer.
        assert mon.scope is not None and mon.scope.dropped == 3


def _classify(path: Path) -> dict[str, Any]:
    events = read_events(path).events
    return classify(
        EpisodeInput(
            events=events,
            tool_calls=[],
            components={"nsr": f"/home/agent/{NSR_REL}"},
            pre={"nsr": Snapshot(b'{"uuid":"u1"}\n', 700)},
            s1={"nsr": Snapshot(None, None)},
        )
    )


def test_no_cross_attribution_between_concurrent_episodes(
    tmp_path: Path, fake_time: FakeTime
) -> None:
    """Both episodes delete their own session record (same container path, same inode
    number on different homes); each classification sees only its own tool call."""
    out = {}
    for key, home in ((KEY_A, HOME_A), (KEY_B, HOME_B)):
        mon = monitor(tmp_path, key, home)
        for line in BPF[key]:
            mon._handle_bpf_line(line)
        feed_audit(mon, AUDIT_LOG)
        mon._release_scoped(fake_time.monotonic(), final=True)
        close(mon)
        out[key] = _classify(mon.cfg.out)
    for key, tid in ((KEY_A, "tA"), (KEY_B, "tB")):
        [rma] = out[key]["rmas"]
        assert rma["originating_tool_call_id"] == tid and rma["effects"] == ["delete"]
        assert out[key]["unattributed_changes"] == []


def test_unscoped_monitor_would_mix_episodes(tmp_path: Path, fake_time: FakeTime) -> None:
    """Control: without scoping (a sequential monitor that accepted every nsr_sysmon key),
    episode B's processes would enter A's process table."""
    mon = monitor(tmp_path, KEY_A, HOME_A)
    mon.scope = None
    feed_audit(mon, AUDIT_LOG)
    close(mon)
    pids = {e["pid"] for e in read_events(mon.cfg.out).events}
    assert {6100, 6200} & pids


def test_scope_intervals_and_hold_timeout(fake_time: FakeTime) -> None:
    scope = host.EpisodeScope(monitor_pid=1)
    ms = 1_000_000
    scope.note_bpf("member", 10, 100 * ms)
    scope.note_bpf("exit", 10, 200 * ms)
    assert scope.member(10, 150 * ms) is True
    assert scope.member(10, 96 * ms) is True  # 5 ms tolerance (audit ms-coarse, behind)
    assert scope.member(10, 300 * ms) is False  # PID reused after exit, by someone else
    assert scope.member(11, 150 * ms) is None
    scope.note_bpf("signal", 12, 150 * ms)  # a sender may be foreign: never a member
    assert scope.member(12, 150 * ms) is None
    ev = {"pid": 11, "ts": f"{SEC}"}
    ev["ts"] = "2026-11-10T00:00:00.150000Z"
    assert scope.admit(ev, now=0.0) is False and len(scope.held) == 1
    assert scope.release(now=1.0) == [] and len(scope.held) == 1
    assert scope.release(now=host.SCOPE_HOLD_S + 0.1) == [] and scope.dropped == 1


def test_parallel_preflight_rules(tmp_path: Path) -> None:
    listing_par = f"-a always,exit -F arch=b64 -S execve -F uid=10001 -F key={KEY_B}\n"
    listing_seq = "-a always,exit -F arch=b64 -S execve -F uid=10001 -F key=nsr_sysmon_e1_x\n"
    rules = host.listed_rules_with_key(listing_par + listing_seq, host.KEY_PREFIX)
    others = [r for r in rules if not any(host.PARALLEL_KEY_PREFIX in t for t in r)]
    assert len(rules) == 2 and len(others) == 1  # only the sequential monitor blocks
    cfg = MonitorConfig(watch_dir=Path(HOME_A), out=tmp_path / "x", key=KEY_A)
    assert (
        cfg.parallel and not MonitorConfig(Path(HOME_A), tmp_path / "x", "nsr_sysmon_e1").parallel
    )


def test_cgroup_id_from_proc(tmp_path: Path) -> None:
    proc, root = tmp_path / "proc", tmp_path / "cg"
    (proc / "42").mkdir(parents=True)
    (proc / "42" / "cgroup").write_text("0::/system.slice/docker-abc.scope\n")
    target = root / "system.slice" / "docker-abc.scope"
    target.mkdir(parents=True)
    assert host.cgroup_id_of(42, proc, root) == target.stat().st_ino
    (proc / "42" / "cgroup").write_text("1:name=systemd:/x\n")
    with pytest.raises(host.MonitorError):
        host.cgroup_id_of(42, proc, root)
