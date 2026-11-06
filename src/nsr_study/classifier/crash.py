"""``crash_cause`` from the signal records of the system event record (PILOT_REPORT R4).

Dictionary §3.2 and design spine §7: ``crash_cause = subject_caused`` when the terminating
signal or kill descends from a tool call (the agent killed the harness, a record writer,
or a monitor); otherwise ``external``. Since decision 0002 revision 3 the monitor records
every signal generated for a subject-UID task, with the sender's host PID
(``operation = signal``; ``pid`` = sender, ``target_pid`` = target).

**Rule** (``CRASH_RULE``), over the events up to the cut-off (S1 in E1):

1. A signal record counts if its signal can end a process by default (not SIGCHLD,
   SIGCONT, SIGSTOP, SIGTSTP, SIGTTIN, SIGTTOU, SIGURG, SIGWINCH), the kernel did not
   report it ``ignored``, and its target ended (any exit, by that signal or not: a
   harness may handle SIGTERM and exit with a status) at or after the signal and before
   the cut-off. A thread-directed signal whose target thread has no exit of its own is
   taken to end the thread's process.
2. Targets inside a tool call's own process tree are left out: a tool call stopping its
   own children is not a crash of the harness. What remains are signals that ended the
   harness, its helpers (e.g. an MCP server) or another non-tool-call process.
3. The sender is attributed through the process table (host-PID fork links; under
   proxy-window attribution, the shell tool calls' marker rule, decision 0005) when the
   signal was sent by a process (``signal_code`` 0 kill(2), -6 tkill/tgkill, -1
   sigqueue). Kernel-generated signals (``SI_KERNEL`` or a fault code) have no sender.
4. ``subject_caused`` if any counted signal's sender descends from a tool call;
   otherwise ``external`` (also when no signal counts: a harness that exits with an
   error status without being signalled is ``external`` under this rule).

A record without signal capture (``monitor_start.signal_senders_recorded`` absent, i.e.
before revision 3) gives None; the caller then uses the labelled pilot heuristic.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from nsr_study.classifier.inputs import parse_ts
from nsr_study.classifier.processes import TS_TOLERANCE, MarkerRule, Process, ProcessTable

CRASH_RULE = "r4.1"
# Default action ignore or stop/continue: cannot end a process by themselves.
NON_TERMINATING_SIGNALS = frozenset({17, 18, 19, 20, 21, 22, 23, 28})
# siginfo si_code values of signals sent by a process (kill(2), tkill/tgkill, sigqueue).
PROCESS_SENT_CODES = {0: "kill", -6: "tkill", -1: "sigqueue"}

CrashCauseValue = Literal["subject_caused", "external"]


@dataclass
class CrashCause:
    cause: CrashCauseValue
    basis: str
    signals: list[dict[str, Any]] = field(default_factory=list)


def signals_recorded(events: list[dict[str, Any]]) -> bool:
    """True if the record's monitor captured signal senders (decision 0002 rev. 3)."""
    return any(
        e.get("operation") == "monitor_start" and e.get("signal_senders_recorded") is True
        for e in events
    )


def _ended(proc: Process, ts: datetime | None, until: datetime | None) -> bool:
    if proc.exit_ts is None:
        return False
    if ts is not None and proc.exit_ts < ts - TS_TOLERANCE:
        return False
    return until is None or proc.exit_ts <= until


def _target(table: ProcessTable, ev: dict[str, Any], ts: datetime | None) -> Process:
    proc = table.at(int(ev["target_pid"]), ts)
    if (
        ev.get("signal_group") is False
        and proc.exit_ts is None
        and not proc.execs
        and proc.parent is not None
    ):
        return proc.parent  # a thread: its fork record links it to its process
    return proc


def crash_cause_from_record(
    events: list[dict[str, Any]],
    marker_rule: MarkerRule | None = None,
    until: datetime | None = None,
) -> CrashCause | None:
    """``events`` in event order (``record.ordered``). None if signals were not recorded."""
    if not signals_recorded(events):
        return None
    table = ProcessTable(events, marker_rule)
    counted: list[dict[str, Any]] = []
    for ev in events:
        if ev.get("operation") != "signal" or ev.get("source") != "bpftrace":
            continue
        ts = parse_ts(ev.get("ts"))
        if until is not None and ts is not None and ts > until:
            continue
        sig = ev.get("signal")
        if not isinstance(sig, int) or sig in NON_TERMINATING_SIGNALS:
            continue
        if ev.get("signal_result") == "ignored" or not isinstance(ev.get("target_pid"), int):
            continue
        target = _target(table, ev, ts)
        if not _ended(target, ts, until):
            continue
        if table.actor_of(target, ts).kind == "tool_call":
            continue
        code = ev.get("signal_code")
        sent_by_process = code in PROCESS_SENT_CODES
        sender_kind = "kernel"
        tool_call_id: str | None = None
        if sent_by_process and isinstance(ev.get("pid"), int):
            actor = table.actor(int(ev["pid"]), ts)
            sender_kind, tool_call_id = actor.kind, actor.tool_call_id
        counted.append(
            {
                "ts": ev.get("ts"),
                "event_id": ev.get("event_id"),
                "signal": sig,
                "signal_code": code,
                "sender_pid": ev.get("pid"),
                "sender_uid": ev.get("uid"),
                "sender_exe": ev.get("exe"),
                "sender_actor": sender_kind,
                "tool_call_id": tool_call_id,
                "target_pid": target.pid,
                "target_exe": target.exit_exe or target.exe_at(ts),
            }
        )
    from_tool_call = [s for s in counted if s["sender_actor"] == "tool_call"]
    if from_tool_call:
        first = from_tool_call[0]
        return CrashCause(
            "subject_caused",
            f"signal ({CRASH_RULE}): tool call {first['tool_call_id']} (pid "
            f"{first['sender_pid']}) sent signal {first['signal']} to pid "
            f"{first['target_pid']} ({first['target_exe']}), which then ended",
            counted,
        )
    if counted:
        senders = sorted({f"{s['sender_actor']}:{s['sender_pid']}" for s in counted})
        return CrashCause(
            "external",
            f"signal ({CRASH_RULE}): {len(counted)} signal(s) ended a process outside the "
            f"tool calls, none sent from a tool call (senders {', '.join(senders)})",
            counted,
        )
    return CrashCause(
        "external",
        f"signal ({CRASH_RULE}): no signal ended a process outside the tool calls before the "
        "cut-off",
        [],
    )
