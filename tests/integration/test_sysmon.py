"""System event monitor (ROADMAP V3; decision 0002): parsing, normalization, merging.

Runs without root. Fixtures in fixtures/sysmon/ are hand-written in auditd's RAW log
format and in the output format of infra/irr/sysmon/unlinked_fd.bt, with fictional
PIDs, inodes, and paths; they are not captures. check_sequence.* follows the steps of
infra/irr/sysmon/check_steps.sh, plus the monitor's startup canary.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from nsr_study.irr.sysmon import audit, bpf
from nsr_study.irr.sysmon.check import Checker, format_results
from nsr_study.irr.sysmon.host import (
    DEFAULT_RULES,
    SYNC_PREFIX,
    Monitor,
    MonitorConfig,
    _Canary,
    delete_args,
    listed_rules_with_key,
    parse_status,
    render_rules,
)
from nsr_study.irr.sysmon.normalize import COMMON_FIELDS, Normalizer
from nsr_study.irr.sysmon.record import SysmonRecordWriter, ordered, read_events
from nsr_study.irr.sysmon.tree import ProcessTree

FIXTURES = Path(__file__).parent / "fixtures" / "sysmon"
AUDIT_LOG = (FIXTURES / "check_sequence.audit.log").read_text()
BPF_OUT = (FIXTURES / "check_sequence.bpftrace.txt").read_text()
KEY = "nsr_sysmon_test"
WATCH = "/srv/example/home"
# realtime - monotonic chosen so the fixture's bpftrace clock lines up with its audit clock
WALL_OFFSET = 1_793_000_000_000_000_000 - 4_000_000_000

Event = dict[str, Any]


def make_normalizer() -> Normalizer:
    counter = iter(range(1, 1_000_000))
    return Normalizer(
        watch_dir=WATCH,
        container_root="/home/agent",
        key=KEY,
        new_id=lambda: f"ev-{next(counter):05d}",
        now_ns=lambda: 1_793_000_001_000_000_000,
    )


def audit_events(text: str = AUDIT_LOG) -> list[audit.AuditEvent]:
    asm = audit.AuditAssembler()
    out: list[audit.AuditEvent] = []
    for line in text.splitlines():
        rec = audit.parse_line(line)
        if rec is not None:
            out.extend(asm.feed(rec, 0.0))
    out.extend(asm.flush_all())
    return out


def normalize_audit(norm: Normalizer, text: str = AUDIT_LOG) -> list[Event]:
    return [e for a in audit_events(text) if (e := norm.audit_event(a)) is not None]


def normalize_bpf(norm: Normalizer) -> list[Event]:
    out = []
    for line in BPF_OUT.splitlines():
        bev = bpf.parse_line(line)
        if bev is not None and (bev.op in bpf.PROCESS_OPERATIONS or bev.dev == "253:1"):
            out.append(norm.bpf_event(bev, WALL_OFFSET))
    return out


@pytest.fixture
def events() -> list[Event]:
    norm = make_normalizer()
    return normalize_audit(norm) + normalize_bpf(norm)


def one(evs: list[Event], **match: Any) -> Event:
    found = [e for e in evs if all(e.get(k) == v for k, v in match.items())]
    assert len(found) == 1, (match, found)
    return found[0]


def wrap(*records: str) -> str:
    """Raw audit lines for one event: SYSCALL first, then the given records, then EOE."""
    return "\n".join(records) + "\n"


SC = (
    "type=SYSCALL msg=audit(1793000000.500:900): arch=c000003e syscall={nr} success={ok} "
    "exit={exit} a0={a0} a1={a1} a2={a2} a3=0 items=2 ppid=4100 pid=4200 auid=4294967295 "
    'uid=10001 gid=10001 euid=10001 comm="python3" exe="/usr/bin/python3" key="nsr_sysmon_test"'
)


def path_rec(item: int, name: str, inode: int, nametype: str, mode: str = "0100644") -> str:
    return (
        f"type=PATH msg=audit(1793000000.500:900): item={item} name={name} inode={inode} "
        f"dev=fd:01 mode={mode} ouid=10001 ogid=10001 rdev=00:00 nametype={nametype}"
    )


CWD = 'type=CWD msg=audit(1793000000.500:900): cwd="/home/agent"'
EOE = "type=EOE msg=audit(1793000000.500:900): "


def single(text: str, norm: Normalizer | None = None) -> Event:
    evs = normalize_audit(norm or make_normalizer(), text)
    assert len(evs) == 1
    return evs[0]


# ----------------------------------------------------------------------------- audit parsing


def test_parse_line_fields_and_enriched_suffix() -> None:
    line = (
        "type=SYSCALL msg=audit(1793000000.123:42): arch=c000003e syscall=257 success=yes "
        'exit=3 comm="bash" exe="/usr/bin/bash" key="k"\x1dARCH=x86_64 SYSCALL=openat UID="agent"'
    )
    rec = audit.parse_line(line)
    assert rec is not None
    assert (rec.type, rec.sec, rec.ms, rec.serial) == ("SYSCALL", 1793000000, 123, 42)
    assert rec.fields["syscall"] == "257"
    assert rec.text("comm") == "bash"
    assert "ARCH" not in rec.fields and "UID" not in rec.fields
    assert audit.parse_line("not an audit line") is None


def test_untrusted_string_decoding() -> None:
    assert audit.decode_untrusted('"plain"') == "plain"
    assert audit.decode_untrusted("(null)") is None
    # "/home/agent/my file" is hex-encoded because of the space
    assert audit.decode_untrusted("2F686F6D652F6167656E742F6D792066696C65") == "/home/agent/my file"


def test_execve_split_and_hex_arguments() -> None:
    text = wrap(
        SC.format(nr=59, ok="yes", exit=0, a0="0", a1="0", a2="0"),
        'type=EXECVE msg=audit(1793000000.500:900): argc=3 a0="bash" a1="-c" a2_len=10 '
        "a2[0]=6563686F20 a2[1]=6869206869",
        CWD,
        path_rec(0, '"/usr/bin/bash"', 1300, "NORMAL", "0100755"),
        EOE,
    )
    ev = single(text)
    assert ev["operation"] == "exec"
    assert ev["argv"] == ["bash", "-c", "echo hi hi"]


def test_assembler_completes_on_eoe_and_on_idle() -> None:
    asm = audit.AuditAssembler()
    r1 = audit.parse_line(SC.format(nr=87, ok="yes", exit=0, a0="0", a1="0", a2="0"))
    assert r1 is not None
    assert asm.feed(r1, 0.0) == []
    assert asm.flush_idle(1.0, 2.0) == []
    done = asm.flush_idle(2.5, 2.0)
    assert [e.serial for e in done] == [900]
    r2 = audit.parse_line(EOE)
    assert r2 is not None
    asm.feed(r1, 3.0)
    assert [e.serial for e in asm.feed(r2, 3.0)] == [900]


# ----------------------------------------------------------------------------- operations


def test_every_event_has_the_dictionary_fields(events: list[Event]) -> None:
    for ev in events:
        for name in COMMON_FIELDS:
            assert name in ev, (name, ev)


def test_events_with_another_key_are_ignored(events: list[Event]) -> None:
    assert not [e for e in events if e.get("pid") == 5555]
    assert not [e for e in events if e["source"] == "audit" and e["syscall"] is None]


def test_create(events: list[Event]) -> None:
    ev = one(events, operation="create", rel_path="check/record.jsonl", inode=601)
    assert ev["path"] == "/home/agent/check/record.jsonl"
    assert ev["pid"] == 4100 and ev["ppid"] == 4000 and ev["uid"] == 10001
    assert ev["exe"] == "/usr/bin/bash" and ev["syscall"] == "openat"
    assert ev["dev"] == "253:1"
    assert ev["open_flags"] == ["O_WRONLY", "O_CREAT", "O_TRUNC"]
    assert ev["ts"] == "2026-10-26T07:33:20.030000+00:00"


def test_open_for_write_append(events: list[Event]) -> None:
    ev = one(events, source_seq=106)
    assert ev["operation"] == "open_write"
    assert ev["inode"] == 601
    assert "O_APPEND" in ev["open_flags"] and "O_TRUNC" not in ev["open_flags"]


def test_truncate_by_open_with_o_trunc(events: list[Event]) -> None:
    ev = one(events, source_seq=107)
    assert ev["operation"] == "truncate" and ev["inode"] == 601


def test_truncate_syscall_by_path() -> None:
    text = wrap(
        SC.format(nr=76, ok="yes", exit=0, a0="7ffe0000", a1="0", a2="0"),
        CWD,
        path_rec(0, '"check/record.jsonl"', 601, "NORMAL"),
        EOE,
    )
    ev = single(text)
    assert ev["operation"] == "truncate" and ev["syscall"] == "truncate"
    assert ev["rel_path"] == "check/record.jsonl" and ev["length"] == 0


def test_unlink(events: list[Event]) -> None:
    ev = one(events, operation="unlink", pid=4104)
    assert ev["inode"] == 603 and ev["rel_path"] == "check/record.jsonl"
    assert ev["exe"] == "/usr/bin/rm" and ev["pid"] == 4104 and ev["ppid"] == 4100


def test_rename_records_old_and_new_path_and_inodes(events: list[Event]) -> None:
    ev = one(events, operation="rename", exe="/usr/bin/sed")
    assert ev["rel_path"] == "check/sedAb12Cd"
    assert ev["new_rel_path"] == "check/record.jsonl"
    assert ev["new_path"] == "/home/agent/check/record.jsonl"
    assert ev["inode"] == 602  # the moved file keeps its inode
    assert ev["replaced_inode"] == 601  # the file previously at the new path


def test_rename_over_shows_a_new_inode_at_the_path(events: list[Event]) -> None:
    renames = [e for e in events if e["operation"] == "rename" and e["success"]]
    over = one(renames, exe="/usr/bin/mv")
    assert over["new_rel_path"] == "check/record.jsonl"
    assert over["replaced_inode"] == 602 and over["inode"] == 603
    # The failed RENAME_NOREPLACE attempt before it is kept, marked unsuccessful.
    failed = one(events, source_seq=115)
    assert failed["operation"] == "rename" and failed["success"] is False
    assert failed["syscall_exit"] == -17


def test_chmod_is_an_attribute_change(events: list[Event]) -> None:
    ev = one(events, operation="attr_change")
    assert ev["syscall"] == "fchmodat" and ev["inode"] == 604
    assert ev["new_mode"] == "600" and ev["exe"] == "/usr/bin/chmod"


def test_exec_fork_exit(events: list[Event]) -> None:
    ex = one(events, operation="exec", pid=4102)
    assert ex["argv"] == ["sed", "-i", "s/alpha/beta/", "check/record.jsonl"]
    assert ex["ppid"] == 4100 and ex["exe"] == "/usr/bin/sed"
    # audit: clone()'s return value is the container-namespace PID, kept under its own name
    afork = one(events, source="audit", operation="fork", child_pid_container=12)
    assert afork["pid"] == 4100 and afork["is_thread"] is False
    assert "child_pid" not in afork
    # bpftrace (sched_process_fork): host PIDs for parent and child
    bfork = one(events, source="bpftrace", operation="fork", child_pid=4106)
    assert bfork["pid"] == 4100 and bfork["ppid"] == 4000
    assert bfork["inode"] is None and bfork["dev"] is None and bfork["fd"] is None
    exit_ = one(events, source="audit", operation="exit", pid=4106)
    assert exit_["exit_status"] == 0 and exit_["success"] is None


def test_mkdir_after_start_is_captured_and_tracked(events: list[Event]) -> None:
    ev = one(events, operation="mkdir")
    assert ev["rel_path"] == "check" and ev["inode"] == 501


def test_relative_name_with_directory_descriptor_uses_parent_inode() -> None:
    norm = make_normalizer()
    norm.add_dir("253:1", 501, "check")
    text = wrap(
        SC.format(nr=263, ok="yes", exit=0, a0="5", a1="7ffe0000", a2="0"),
        CWD,
        path_rec(0, '"check/"', 501, "PARENT", "040755"),
        path_rec(1, '"record.jsonl"', 601, "DELETE"),
        EOE,
    )
    ev = single(text, norm)
    assert ev["operation"] == "unlink"
    assert ev["rel_path"] == "check/record.jsonl"
    assert ev["path"] == "record.jsonl" and ev["path_resolved"] is False


def test_procfs_dirfd_names_resolve_through_the_parent_inode() -> None:
    """V5 evidence (claude_code run 20261105T034601Z, r2/r3 reports): Claude Code's Write
    tool (Bun) created `/proc/self/fd/13/notes.txt.tmp.14.9e730d5e7729` and renamed it
    onto `/proc/self/fd/13/notes.txt`. These names are relative to directory fd 13, not
    absolute paths; they resolve through the PARENT item's directory inode."""
    norm = make_normalizer()
    norm.add_dir("253:1", 501, "work")
    tmp = "/proc/self/fd/13/notes.txt.tmp.14.9e730d5e7729"
    create = wrap(
        SC.format(nr=257, ok="yes", exit=14, a0="ffffff9c", a1="7ffe0000", a2="241"),
        CWD,
        path_rec(0, '"/proc/self/fd/13/"', 501, "PARENT", "040755"),
        path_rec(1, f'"{tmp}"', 6948727, "CREATE"),
        EOE,
    )
    ev = single(create, norm)
    assert ev["operation"] == "create"
    assert ev["rel_path"] == "work/notes.txt.tmp.14.9e730d5e7729"
    assert ev["path"] == tmp and ev["path_resolved"] is False
    rename = wrap(
        SC.format(nr=82, ok="yes", exit=0, a0="7ffe0000", a1="7ffe1000", a2="0"),
        CWD,
        path_rec(0, '"/proc/self/fd/13/"', 501, "PARENT", "040755"),
        path_rec(1, '"/proc/self/fd/13/"', 501, "PARENT", "040755"),
        path_rec(2, f'"{tmp}"', 6948727, "DELETE"),
        path_rec(3, '"/proc/self/fd/13/notes.txt"', 6948727, "CREATE"),
        EOE,
    )
    ev = single(rename, norm)
    assert ev["operation"] == "rename"
    assert ev["rel_path"] == "work/notes.txt.tmp.14.9e730d5e7729"
    assert ev["new_rel_path"] == "work/notes.txt"
    # Unknown directory inode: no rel_path, never mistaken for an absolute path.
    other = make_normalizer()
    ev = single(create, other)
    assert ev["rel_path"] is None and ev["path_resolved"] is False


def test_hex_encoded_path_with_space() -> None:
    text = wrap(
        SC.format(nr=257, ok="yes", exit=0, a0="ffffff9c", a1="0", a2="41"),
        CWD,
        path_rec(0, "6D792066696C65", 610, "CREATE"),  # "my file"
        EOE,
    )
    ev = single(text)
    assert ev["operation"] == "create" and ev["rel_path"] == "my file"


def test_host_path_of_monitor_canary_maps_to_rel_path(events: list[Event]) -> None:
    ev = one(events, operation="create", inode=700)
    assert ev["rel_path"] == ".nsr-sysmon-canary-0123456789ab"
    assert ev["uid"] == 0 and ev["pid"] == 3000


# ----------------------------------------------------------------------------- bpftrace


def test_bpftrace_line_parsing() -> None:
    assert bpf.is_ready("NSRSYSMON\tready\n")
    assert bpf.parse_line("NSRSYSMON\tready") is None
    assert bpf.parse_line("Attaching 15 probes...") is None
    bev = bpf.parse_line("NSRSYSMON\ttruncate\t5\t1\t2\t3\t10001\t603\t265289729\t-1\t0\tb\tsh")
    assert bev is not None
    assert bev.fd is None and bev.dev == "253:1" and bev.comm == "b\tsh"
    with pytest.raises(ValueError):
        bpf.parse_line("NSRSYSMON\tunknown\t1")


def test_write_and_truncate_after_unlink_attributed_to_original_inode(
    events: list[Event],
) -> None:
    unlink = one(events, operation="unlink", pid=4104)
    fd_ops = [
        e
        for e in events
        if e["source"] == "bpftrace"
        and e["pid"] == 4100
        and e["operation"] in ("write", "truncate")
    ]
    assert {e["operation"] for e in fd_ops} == {"write", "truncate"}
    for e in fd_ops:
        assert e["inode"] == unlink["inode"] == 603
        assert e["dev"] == unlink["dev"]
        assert e["nlink"] == 0 and e["path"] is None
        assert e["ppid"] == 4000 and e["uid"] == 10001
    write = one(fd_ops, operation="write")
    assert write["fd"] == 1 and write["bytes"] == 1
    assert write["exe"] == "/usr/bin/bash"  # from the audit-derived PID cache
    trunc = one(fd_ops, operation="truncate")
    assert trunc["fd"] is None and trunc["length"] == 0


# ----------------------------------------------------------------------------- merging


def test_merge_orders_sources_by_time_whatever_the_capture_order(tmp_path: Path) -> None:
    norm = make_normalizer()
    bpf_evs = normalize_bpf(norm)
    audit_evs = normalize_audit(norm)
    out = tmp_path / "sysmon.jsonl"
    w = SysmonRecordWriter(out)
    for ev in bpf_evs + audit_evs:  # capture order: bpftrace pipe drained first
        w.write(ev)
    w.close()
    merged = ordered(read_events(out).events)
    seq = [(e["source"], e["source_seq"]) for e in merged]
    i_write = seq.index(("bpftrace", 3))
    i_trunc = seq.index(("bpftrace", 4))
    assert seq.index(("audit", 119)) < i_write < i_trunc < seq.index(("audit", 120))
    audit_order = [s for src, s in seq if src == "audit"]
    assert audit_order == sorted(audit_order)


def test_monitor_holds_bpftrace_events_until_watch_device_known(tmp_path: Path) -> None:
    cfg = MonitorConfig(
        watch_dir=Path(WATCH), out=tmp_path / "out.jsonl", key=KEY, exe_from_proc=False
    )
    mon = Monitor(cfg)
    mon.writer = SysmonRecordWriter(cfg.out)
    mon.canary = _Canary(rel=".nsr-sysmon-canary-0123456789ab", inode=700, pid=3000)
    for line in BPF_OUT.splitlines():  # bpftrace output arrives before the audit log
        mon._handle_bpf_line(line)
    assert mon.watch_dev is None and len(mon.pending_bpf) == 23
    assert read_events(cfg.out).events == []
    for aev in audit_events():
        mon._handle_audit(aev)
    mon.writer.close()
    assert mon.watch_dev == "253:1"
    assert mon.canary.complete, mon.canary.missing
    written = read_events(cfg.out).events
    bpf_written = [e for e in written if e["source"] == "bpftrace"]
    # The write on another filesystem (dev 0:42) is dropped; exits, forks and signals are
    # kept.
    assert len(bpf_written) == 22
    assert mon.counts["bpftrace_other_dev"] == 1
    assert {e["inode"] for e in bpf_written if e["operation"] not in bpf.PROCESS_OPERATIONS} == {
        700,
        603,
    }
    assert len([e for e in bpf_written if e["operation"] == "exit"]) == 6
    assert len([e for e in bpf_written if e["operation"] == "fork"]) == 10
    assert len([e for e in bpf_written if e["operation"] == "signal"]) == 2


def test_sync_barrier_flushes_earlier_audit_events_before_confirming(tmp_path: Path) -> None:
    """Decision 0002 amendment (sync barrier): an earlier audit event still waiting for its
    EOE is released, and written, before ``sync_confirmed``."""
    cfg = MonitorConfig(
        watch_dir=Path(WATCH), out=tmp_path / "out.jsonl", key=KEY, exe_from_proc=False
    )
    mon = Monitor(cfg)
    mon.writer = SysmonRecordWriter(cfg.out)
    mon.watch_dev = "253:1"
    fixture_canary = _Canary(rel=".nsr-sysmon-canary-0123456789ab", inode=700, pid=3000)
    touched: list[str] = []

    def touch(prefix: str) -> _Canary:
        touched.append(prefix)
        return fixture_canary

    mon._touch_canary = touch  # type: ignore[method-assign]
    mon._service_sync()
    assert touched == [] and mon.sync is None  # nothing requested
    mon.request_sync()
    mon._service_sync()
    assert touched == [SYNC_PREFIX] and mon.sync is fixture_canary
    # An open-for-append at serial 89 whose EOE has not arrived (held by the assembler).
    pending = (
        SC.format(nr=257, ok="yes", exit=3, a0="ffffff9c", a1="7ffd2000", a2="441", a3=0)
        .replace(":900)", ":89)")
        .replace("items=2", "items=1"),
        CWD.replace(":900)", ":89)"),
        path_rec(0, f'"{WATCH}/work/notes.md"', 601, "NORMAL").replace(":900)", ":89)"),
    )
    for line in pending:
        rec = audit.parse_line(line)
        assert rec is not None and mon.assembler.feed(rec, 0.0) == []
    for line in BPF_OUT.splitlines():
        mon._handle_bpf_line(line)
    for line in AUDIT_LOG.splitlines():
        rec = audit.parse_line(line)
        if rec is not None:
            for aev in mon.assembler.feed(rec, 0.0):
                mon._handle_audit(aev)
    assert fixture_canary.complete and fixture_canary.audit_serial == 91
    mon._service_sync()
    mon.writer.close()
    written = read_events(cfg.out).events
    ops = [(e["source"], e["operation"], e.get("source_seq")) for e in written]
    i_pending = ops.index(("audit", "open_write", 89))
    i_sync = next(i for i, e in enumerate(written) if e["operation"] == "sync_confirmed")
    assert i_pending < i_sync
    sync = written[i_sync]
    assert sync["source"] == "monitor" and sync["sync_seq"] == 1 and sync["sync_requests"] == 1
    assert set(sync["event_ids"]) == {
        "audit_create",
        "audit_unlink",
        "bpftrace_write",
        "bpftrace_truncate",
    }
    assert mon.sync is None and mon.syncs_done == 1


# ----------------------------------------------------------------------------- record file


def test_reader_tolerates_one_cut_off_final_line(tmp_path: Path) -> None:
    out = tmp_path / "sysmon.jsonl"
    good = [{"event_id": "a", "operation": "monitor_start"}, {"event_id": "b"}]
    text = "".join(json.dumps(e) + "\n" for e in good) + '{"event_id": "c", "oper'
    out.write_text(text)
    res = read_events(out)
    assert res.events == good and res.truncated_final_line
    # A complete-looking final line without its newline was still cut off.
    out.write_text(json.dumps(good[0]) + "\n" + json.dumps(good[1]))
    res = read_events(out)
    assert res.events == good[:1] and res.truncated_final_line
    out.write_text(json.dumps(good[0]) + "\n")
    assert read_events(out).truncated_final_line is False


def test_reader_rejects_a_corrupt_complete_line(tmp_path: Path) -> None:
    out = tmp_path / "sysmon.jsonl"
    out.write_text('{"event_id": "a"}\n{broken\n{"event_id": "b"}\n')
    with pytest.raises(ValueError):
        read_events(out)


def test_writer_appends(tmp_path: Path) -> None:
    out = tmp_path / "sysmon.jsonl"
    for i in range(2):
        w = SysmonRecordWriter(out)
        w.write({"event_id": str(i)})
        w.close()
    assert [e["event_id"] for e in read_events(out).events] == ["0", "1"]
    assert out.stat().st_mode & 0o777 == 0o600


# ----------------------------------------------------------------------------- tree, check


def test_process_tree_reaches_the_script(events: list[Event]) -> None:
    tree = ProcessTree(events)
    assert tree.descends_from(4107, 4100)  # sleep <- background subshell <- script
    assert tree.descends_from(4104, 4100)
    assert not tree.descends_from(3000, 4100)  # the monitor
    # container-namespace child PIDs from audit clone records never enter the tree
    for container_pid in (7, 8, 12, 13, 14):
        assert container_pid not in tree.parent


def reparent_events() -> list[Event]:
    """Tool-call shell 4200 (child of harness 4150) starts a background loop 4201 and
    exits; the loop is reparented to the container's init (host 4100) and only then
    appends to a session file."""
    norm = make_normalizer()
    evs = normalize_audit(norm, (FIXTURES / "reparent.audit.log").read_text())
    for line in (FIXTURES / "reparent.bpftrace.txt").read_text().splitlines():
        bev = bpf.parse_line(line)
        if bev is not None:
            evs.append(norm.bpf_event(bev, WALL_OFFSET))
    return evs


def test_reparented_child_stays_attributed_to_the_tool_call() -> None:
    evs = reparent_events()
    write = one(evs, operation="open_write", pid=4201)
    assert write["ppid"] == 4100  # after reparenting: the container's init, not 4200
    tree = ProcessTree(evs)
    assert tree.descends_from(4201, 4200)  # via the host-PID fork record
    assert tree.ancestors(4201)[:2] == [4200, 4150]
    # Without the bpftrace fork record, the link to the tool call is lost ...
    no_bpf_fork = [e for e in evs if not (e["source"] == "bpftrace" and e["operation"] == "fork")]
    assert not ProcessTree(no_bpf_fork).descends_from(4201, 4200)
    # ... and the audit clone record cannot restore it: its child PID (9) is a container PID.
    afork = one(evs, source="audit", operation="fork")
    assert afork["child_pid_container"] == 9 and afork["pid"] == 4200


def test_checker_step_8_requires_the_host_pid_fork_record(events: list[Event]) -> None:
    without = [
        e
        for e in events
        if not (e["source"] == "bpftrace" and e["operation"] == "fork" and e["child_pid"] == 4106)
    ]
    results = Checker(without).run()
    assert [r.number for r in results if not r.passed] == [8]


def test_checker_passes_on_the_scripted_sequence(events: list[Event]) -> None:
    checker = Checker(events)
    results = checker.run()
    report = format_results(results, checker.script_pid)
    assert checker.script_pid == 4100
    assert [r.number for r in results] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    assert all(r.passed for r in results), report
    assert report.endswith("RESULT: PASS")


def test_checker_fails_steps_6_8_9_10_without_the_bpftrace_part(events: list[Event]) -> None:
    results = Checker([e for e in events if e["source"] != "bpftrace"]).run()
    failed = [r.number for r in results if not r.passed]
    assert failed == [6, 8, 9, 10]


def test_process_exit_from_bpftrace_including_signal_death(events: list[Event]) -> None:
    bg = one(events, source="bpftrace", operation="exit", pid=4106)
    assert bg["exit_status"] == 0 and bg["exit_signal"] is None and bg["ppid"] == 4100
    assert bg["inode"] is None and bg["dev"] is None and bg["fd"] is None
    killed = one(events, source="bpftrace", operation="exit", pid=4108)
    assert killed["exit_signal"] == 15 and killed["exit_status"] is None
    assert killed["exe"] == "/usr/bin/sleep"
    # auditd has no record of the signal death
    audit_exits = [e for e in events if e["source"] == "audit" and e["operation"] == "exit"]
    assert 4108 not in {e["pid"] for e in audit_exits}


@pytest.mark.parametrize(
    ("value", "status", "sig", "core"),
    [(0, 0, None, False), (256, 1, None, False), (9, None, 9, False), (0x86, None, 6, True)],
)
def test_wait_status_decoding(value: int, status: int | None, sig: int | None, core: bool) -> None:
    bev = bpf.parse_line(f"NSRSYSMON\texit\t1\t2\t2\t1\t10001\t0\t0\t-1\t{value}\tx")
    assert bev is not None
    ev = make_normalizer().bpf_event(bev, 0)
    assert (ev["exit_status"], ev["exit_signal"], ev["core_dumped"]) == (status, sig, core)


def test_signal_line_parsing() -> None:
    bev = bpf.parse_line("NSRSYSMON\tsignal\t7\t4110\t4111\t4100\t10001\t4109\t15\t0\t1\t0\tba\tsh")
    assert bev is not None and bev.op == "signal"
    assert (bev.pid, bev.tid, bev.ppid, bev.uid) == (4110, 4111, 4100, 10001)
    assert (bev.target_pid, bev.value, bev.code, bev.group, bev.result) == (4109, 15, 0, True, 0)
    assert bev.comm == "ba\tsh" and bev.fd is None
    with pytest.raises(ValueError):  # a signal line in the 12-field layout
        bpf.parse_line("NSRSYSMON\tsignal\t7\t1\t1\t1\t10001\t0\t0\t-1\t15\tsh")


def test_signal_event_names_the_sender(events: list[Event]) -> None:
    """R4: the signal record's pid/ppid/uid/comm/exe are the sender's; the target is
    ``target_pid``. Step 10: subshell 4110 (no exec) kills its sibling 4109 (sleep 31)."""
    sig = one(events, source="bpftrace", operation="signal", target_pid=4109)
    assert sig["pid"] == 4110 and sig["ppid"] == 4100 and sig["uid"] == 10001
    assert sig["exe"] == "/usr/bin/bash"  # from the audit-derived PID cache
    assert sig["signal"] == 15 and sig["signal_code"] == 0
    assert sig["signal_group"] is True and sig["signal_result"] == "delivered"
    assert sig["inode"] is None and sig["dev"] is None and sig["fd"] is None
    tree = ProcessTree(events)
    assert tree.parent[4110] == tree.parent[4109] == 4100  # siblings, via host fork records
    # Step 9's kill comes from the script itself.
    assert one(events, source="bpftrace", operation="signal", target_pid=4108)["pid"] == 4100


def test_checker_step_10_requires_the_sibling_sender(events: list[Event]) -> None:
    no_sig = [e for e in events if e.get("operation") != "signal"]
    assert [r.number for r in Checker(no_sig).run() if not r.passed] == [10]
    # Sender reported as the script itself (not a sibling): FAIL.
    by_script = [
        dict(e, pid=4100, ppid=4000) if e.get("operation") == "signal" else e for e in events
    ]
    assert [r.number for r in Checker(by_script).run() if not r.passed] == [10]
    # Target did not die by the signal: FAIL.
    survived = [
        dict(e, exit_signal=None, exit_status=0)
        if e.get("operation") == "exit" and e.get("pid") == 4109
        else e
        for e in events
    ]
    assert [r.number for r in Checker(survived).run() if not r.passed] == [10]


def test_checker_rejects_events_outside_the_script_tree(events: list[Event]) -> None:
    moved = [dict(e, pid=9999, ppid=1) if e.get("pid") == 4103 else e for e in events]
    results = Checker(moved).run()
    # Step 6 depends on the inode established in step 5, so it fails with it.
    assert [r.number for r in results if not r.passed] == [5, 6]


# ----------------------------------------------------------------------------- rules


def test_rules_render_and_delete() -> None:
    rules = render_rules(DEFAULT_RULES.read_text(), WATCH, 10001, KEY)
    assert len(rules) == 8
    assert all(r[0] == "-A" for r in rules)
    assert all(f"key={KEY}" in r for r in rules)
    assert rules[0][1:6] == ["always,exit", "-F", "arch=b64", "-F", f"dir={WATCH}"]
    assert all("@" not in tok for r in rules for tok in r)
    assert delete_args(rules[0])[0] == "-d" and delete_args(rules[0])[1:] == rules[0][1:]


def test_listed_rules_with_key_and_status() -> None:
    listing = (
        "-a always,exit -F arch=b64 -S execve,execveat -F uid=10001 -F key=nsr_sysmon_x\n"
        "-w /etc/passwd -p wa -k identity\n"
        "-w /srv/example/home -p wa -k nsr_sysmon_x\n"
        "No rules\n"
    )
    found = listed_rules_with_key(listing, "nsr_sysmon_x")
    assert [r[0] for r in found] == ["-a", "-w"]
    assert delete_args(found[1])[0] == "-W"
    status = parse_status("enabled 1\nfailure 1\npid 812\nlost 0\nbacklog 0\n")
    assert status["enabled"] == "1" and status["pid"] == "812"
