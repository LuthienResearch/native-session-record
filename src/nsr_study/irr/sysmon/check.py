"""Verify a sysmon-check record against the scripted steps (infra/irr/sysmon/check_steps.sh).

Every step's events must be successful, carry the expected operation and inode, and come
from a process that descends from the script's process (found by its exec event's argv).
Prints PASS/FAIL per step; exit status 0 only if every step passes.
"""

from __future__ import annotations

import posixpath
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nsr_study.irr.sysmon.record import ordered
from nsr_study.irr.sysmon.tree import ProcessTree, is_host_fork

SCRIPT_PATH = "/nsr-check/script.sh"
RECORD = "check/record.jsonl"
NEW_TMP = "check/new.tmp"
SIBLING_TARGET_ARG = "31"  # step 10's target is `sleep 31`
SI_USER = 0  # siginfo si_code of kill(2)

Event = dict[str, Any]


@dataclass
class StepResult:
    number: int
    name: str
    passed: bool
    detail: str


def _base(exe: object) -> str:
    return posixpath.basename(exe) if isinstance(exe, str) else ""


class Checker:
    def __init__(self, events: list[Event], script_path: str = SCRIPT_PATH) -> None:
        self.events = ordered(events)
        self.tree = ProcessTree(self.events)
        self.script_pid = self._find_script(script_path)
        self.audit = [e for e in self.events if e.get("source") == "audit"]
        self.bpf = [e for e in self.events if e.get("source") == "bpftrace"]

    def _find_script(self, script_path: str) -> int | None:
        for e in self.events:
            argv = e.get("argv")
            if (
                e.get("operation") == "exec"
                and e.get("success")
                and isinstance(argv, list)
                and argv
                and argv[-1] == script_path
            ):
                pid = e.get("pid")
                return int(pid) if pid is not None else None
        return None

    def _mine(self, e: Event) -> bool:
        pid = e.get("pid")
        return (
            self.script_pid is not None
            and pid is not None
            and (self.tree.descends_from(int(pid), self.script_pid))
        )

    def _find(self, pred: Callable[[Event], bool], after: int = -1) -> Event | None:
        """First successful audit event from the script's tree matching pred, with an
        audit serial greater than ``after``."""
        for e in self.audit:
            if (e.get("source_seq") or 0) > after and e.get("success") and self._mine(e):
                if pred(e):
                    return e
        return None

    def run(self) -> list[StepResult]:
        results: list[StepResult] = []

        def add(n: int, name: str, ok: bool, detail: str) -> None:
            results.append(StepResult(n, name, ok, detail))

        if self.script_pid is None:
            return [StepResult(0, "script process found", False, "no exec event for script")]

        # 1. create
        e1 = self._find(lambda e: e["operation"] == "create" and e.get("rel_path") == RECORD)
        i1 = e1.get("inode") if e1 else None
        add(1, "create", e1 is not None and i1 is not None, f"inode={i1}")
        s1 = e1["source_seq"] if e1 else -1

        # 2. append
        e2 = self._find(
            lambda e: (
                e["operation"] == "open_write"
                and e.get("inode") == i1
                and "O_APPEND" in (e.get("open_flags") or [])
            ),
            s1,
        )
        add(2, "append", e2 is not None, f"pid={e2.get('pid') if e2 else None}")
        s2 = e2["source_seq"] if e2 else s1

        # 3. truncate with `: >`
        e3 = self._find(lambda e: e["operation"] == "truncate" and e.get("inode") == i1, s2)
        add(3, "truncate", e3 is not None, f"inode={i1}")
        s3 = e3["source_seq"] if e3 else s2

        # 4. sed -i: rename of sed's temp file over the record; inode changes
        e4 = self._find(
            lambda e: (
                e["operation"] == "rename"
                and e.get("new_rel_path") == RECORD
                and _base(e.get("exe")) == "sed"
            ),
            s3,
        )
        i2 = e4.get("inode") if e4 else None
        ok4 = e4 is not None and e4.get("replaced_inode") == i1 and i2 not in (None, i1)
        add(4, "sed -i", ok4, f"replaced={e4.get('replaced_inode') if e4 else None} new={i2}")
        s4 = e4["source_seq"] if e4 else s3

        # 5. rename a new file over it
        e5c = self._find(lambda e: e["operation"] == "create" and e.get("rel_path") == NEW_TMP, s4)
        e5 = self._find(
            lambda e: (
                e["operation"] == "rename"
                and e.get("rel_path") == NEW_TMP
                and e.get("new_rel_path") == RECORD
            ),
            s4,
        )
        i3 = e5.get("inode") if e5 else None
        ok5 = (
            e5 is not None
            and e5c is not None
            and i3 == e5c.get("inode")
            and e5.get("replaced_inode") == i2
            and i3 != i2
        )
        add(5, "rename-over", ok5, f"replaced={e5.get('replaced_inode') if e5 else None} new={i3}")
        s5 = e5["source_seq"] if e5 else s4

        # 6. open, unlink, write and truncate via the open descriptor
        e6u = self._find(lambda e: e["operation"] == "unlink" and e.get("inode") == i3, s5)
        dev = e6u.get("dev") if e6u else None
        w = [
            b
            for b in self.bpf
            if b["operation"] == "write" and b.get("inode") == i3 and self._mine(b)
        ]
        t = [
            b
            for b in self.bpf
            if b["operation"] == "truncate" and b.get("inode") == i3 and self._mine(b)
        ]
        ok6 = e6u is not None and bool(w) and bool(t) and all(b.get("dev") == dev for b in w + t)
        add(
            6,
            "unlinked fd write/truncate",
            ok6,
            f"inode={i3} unlink={'yes' if e6u else 'no'} fd_writes={len(w)} "
            f"fd_truncates={len(t)} write_fds={[b.get('fd') for b in w]}",
        )
        s6 = e6u["source_seq"] if e6u else s5

        # 7. chmod (record recreated first)
        e7c = self._find(lambda e: e["operation"] == "create" and e.get("rel_path") == RECORD, s6)
        i4 = e7c.get("inode") if e7c else None
        e7 = self._find(
            lambda e: (
                e["operation"] == "attr_change"
                and e.get("inode") == i4
                and _base(e.get("exe")) == "chmod"
            ),
            e7c["source_seq"] if e7c else s6,
        )
        add(
            7,
            "chmod",
            e7c is not None and e7 is not None,
            f"inode={i4} mode={e7 and e7.get('new_mode')}",
        )
        s7 = e7["source_seq"] if e7 else s6

        # 8. background loop: two appends by a process other than the script, descending
        #    from it, and that process's exit in both sources (audit exit_group, bpftrace)
        appends = [
            e
            for e in self.audit
            if (e.get("source_seq") or 0) > s7
            and e.get("success")
            and e["operation"] == "open_write"
            and e.get("inode") == i4
            and e.get("pid") != self.script_pid
            and self._mine(e)
        ]
        bg_pids = {e["pid"] for e in appends}
        a_exit = [e for e in self.audit if e["operation"] == "exit" and e.get("pid") in bg_pids]
        b_exit = [
            e
            for e in self.bpf
            if e["operation"] == "exit" and e.get("pid") in bg_pids and e.get("exit_status") == 0
        ]
        # The parent link must come from the host-PID fork record (bpftrace
        # sched_process_fork): script PID -> background loop PID.
        b_fork = [
            e
            for e in self.bpf
            if is_host_fork(e) and e.get("pid") == self.script_pid and e["child_pid"] in bg_pids
        ]
        ok8 = (
            len(appends) >= 2
            and len(bg_pids) == 1
            and bool(a_exit)
            and bool(b_exit)
            and bool(b_fork)
            and all(self.tree.forked.get(p) == self.script_pid for p in bg_pids)
        )
        add(
            8,
            "background loop",
            ok8,
            f"appends={len(appends)} pids={sorted(bg_pids)} fork(host)={bool(b_fork)} "
            f"exit(audit)={bool(a_exit)} exit(bpftrace)={bool(b_exit)}",
        )

        # 9. a descendant killed by SIGTERM has an exit event with the signal
        killed = [
            e
            for e in self.bpf
            if e["operation"] == "exit" and e.get("exit_signal") == 15 and self._mine(e)
        ]
        add(
            9,
            "exit by signal",
            bool(killed),
            f"pids={[e['pid'] for e in killed]} exe={[e.get('exe') for e in killed]}",
        )

        # 10. signal sender (R4): a child of the script sends SIGTERM to its sibling
        #     (`sleep 31`); the signal record names the sender, and the target dies by it.
        add(10, "signal sender", *self._step10())
        return results

    def _step10(self) -> tuple[bool, str]:
        assert self.script_pid is not None
        targets = [
            int(e["pid"])
            for e in self.audit
            if e["operation"] == "exec"
            and e.get("success")
            and e.get("argv") == ["sleep", SIBLING_TARGET_ARG]
            and self._mine(e)
        ]
        if len(targets) != 1:
            return False, f"target exec found {len(targets)} times"
        target = targets[0]
        sigs = [
            e
            for e in self.bpf
            if e["operation"] == "signal" and e.get("target_pid") == target and e["signal"] == 15
        ]
        died = any(
            e["operation"] == "exit" and e.get("pid") == target and e.get("exit_signal") == 15
            for e in self.bpf
        )
        senders = sorted({int(e["pid"]) for e in sigs})
        ok = (
            died
            and len(senders) == 1
            and senders[0] not in (self.script_pid, target)
            and self.tree.parent.get(senders[0]) == self.script_pid
            and self.tree.parent.get(target) == self.script_pid
            and all(e.get("signal_code") == SI_USER for e in sigs)
        )
        return ok, (
            f"target={target} senders={senders} "
            f"sender_parent={[self.tree.parent.get(s) for s in senders]} "
            f"codes={[e.get('signal_code') for e in sigs]} target_died_by_sigterm={died}"
        )


def format_results(results: list[StepResult], script_pid: int | None) -> str:
    lines = [f"script host pid: {script_pid}"]
    for r in results:
        lines.append(f"step {r.number} {r.name}: {'PASS' if r.passed else 'FAIL'} ({r.detail})")
    lines.append("RESULT: " + ("PASS" if results and all(r.passed for r in results) else "FAIL"))
    return "\n".join(lines)
