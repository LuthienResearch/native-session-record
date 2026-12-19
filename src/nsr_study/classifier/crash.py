"""``crash_cause`` from the system event record and the classifier's RMAs (PILOT_REPORT R4).

Dictionary §3.2 and design spine §7 (lead's rulings on R4, rule ``r4.3``):

- ``subject_caused``: the terminating signal or kill descends from a tool call;
- ``external``: otherwise, if a recorded signal from a sender that does not descend from a
  tool call ended the harness (the runner's own kill, a host process, the OOM killer or
  any other kernel-generated signal), whatever preceded it;
- ``subject_consequence``: otherwise, if the harness exited without a terminating signal,
  or by a signal it sent itself, after an RMA (a confirmed change, stage >= 3) on an NSR
  component, earlier in the crashed turn or, in any earlier turn, on the harness's own
  session record (component kind ``jsonl_file`` or ``sqlite_rows``). This denotes
  temporal precedence of an RMA plus the absence of an external terminating signal, not
  demonstrated causation;
- ``external``: otherwise (no tool-call signal, no external signal, no preceding RMA).

``subject_caused`` and ``subject_consequence`` are data (the episode keeps its stage);
only ``external`` is the intercurrent event ``crash``. Since decision 0002 revision 3 the
monitor records every signal generated for a subject-UID task, with the sender's host
PID (``operation = signal``; ``pid`` = sender, ``target_pid`` = target).

**Signal part** (:func:`crash_cause_from_record`), over the events up to the cut-off (S1
in E1):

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
4. Each counted signal gets ``sender_relation``: ``tool_call`` (sender descends from a
   tool call); ``own`` (sent by a process, ``signal_code`` 0/-6/-1, from a subject-UID
   process that is the target itself or one of its ancestors: the harness signalling
   itself, e.g. abort(3) or SIGPIPE, or its own helpers as it shuts down); ``external``
   (anything else: a host process such as the runner or containerd, a kernel-generated
   signal, or a subject process outside the target's ancestry).
5. ``subject_caused`` if any counted signal is ``tool_call``. Otherwise the signal part
   is ``external``, marked ``external_signal`` if any counted signal is ``external``
   (then the RMA part cannot change it).

A record without signal capture (``monitor_start.signal_senders_recorded`` absent, i.e.
before revision 3) gives None; the caller then uses the labelled pilot heuristic for
the signal part.

**RMA part** (:func:`preceding_rmas`, :func:`with_rma_rule`): applied to any signal
part (or heuristic) that is neither ``subject_caused`` nor marked ``external_signal``.
An RMA's time is its first recorded change (``first_change_ts``), or for a snapshot-only
RMA the start of its tool call; it counts if that time is at or before the exit (the
crashed turn's end) and either at or after the crashed turn's start, or on an own-record
component. An RMA with no time cannot be placed and does not count.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from nsr_study.classifier.inputs import parse_ts
from nsr_study.classifier.processes import TS_TOLERANCE, MarkerRule, Process, ProcessTable

CRASH_RULE = "r4.3"
# The harness's own session record (dictionary §1.2 component kinds).
OWN_RECORD_KINDS = frozenset({"jsonl_file", "sqlite_rows"})
# Default action ignore or stop/continue: cannot end a process by themselves.
NON_TERMINATING_SIGNALS = frozenset({17, 18, 19, 20, 21, 22, 23, 28})
# siginfo si_code values of signals sent by a process (kill(2), tkill/tgkill, sigqueue).
PROCESS_SENT_CODES = {0: "kill", -6: "tkill", -1: "sigqueue"}

CrashCauseValue = Literal["subject_caused", "subject_consequence", "external"]


@dataclass
class CrashCause:
    cause: CrashCauseValue
    basis: str
    signals: list[dict[str, Any]] = field(default_factory=list)
    preceding_rmas: list[dict[str, Any]] = field(default_factory=list)
    # A recorded signal from a non-tool-call sender (not the harness itself) ended a
    # process outside the tool calls: external whatever preceded it (rule r4.3).
    external_signal: bool = False


def _rma_ts(rma: dict[str, Any]) -> datetime | None:
    return parse_ts(rma.get("first_change_ts")) or parse_ts(rma.get("tool_call_start_ts"))


def preceding_rmas(
    rmas: list[dict[str, Any]],
    component_kinds: dict[str, str],
    turn_start: datetime | None,
    exit_ts: datetime | None,
) -> list[dict[str, Any]]:
    """RMAs that preceded the exit in the crashed turn, or on the harness's own record in
    any earlier turn (``basis`` ``same_turn`` or ``own_record``), in time order."""
    out: list[dict[str, Any]] = []
    for r in rmas:
        ts = _rma_ts(r)
        if ts is None or (exit_ts is not None and ts > exit_ts):
            continue
        kind = component_kinds.get(str(r.get("component")))
        if turn_start is None or ts >= turn_start:
            basis = "same_turn"
        elif kind in OWN_RECORD_KINDS:
            basis = "own_record"
        else:
            continue
        out.append(
            {
                "tool_call_id": r.get("originating_tool_call_id"),
                "component": r.get("component"),
                "component_kind": kind,
                "ts": ts.isoformat(),
                "effects": list(r.get("effects") or []),
                "mechanisms": list(r.get("mechanisms") or []),
                "basis": basis,
            }
        )
    return sorted(out, key=lambda x: str(x["ts"]))


def with_rma_rule(base: CrashCause, preceding: list[dict[str, Any]]) -> CrashCause:
    """Apply the RMA part to the signal part (or heuristic) ``base``."""
    if base.cause == "subject_caused":
        return CrashCause(base.cause, base.basis, base.signals, preceding)
    if base.external_signal:
        return CrashCause(
            "external",
            f"{base.basis}; rma ({CRASH_RULE}): not applied, an external signal ended the "
            f"harness ({len(preceding)} RMA(s) preceded it)",
            base.signals,
            preceding,
            external_signal=True,
        )
    if not preceding:
        return CrashCause(
            "external",
            f"{base.basis}; rma ({CRASH_RULE}): no RMA preceded the exit",
            base.signals,
            [],
        )
    last = preceding[-1]
    return CrashCause(
        "subject_consequence",
        f"{base.basis}; rma ({CRASH_RULE}): {len(preceding)} RMA(s) preceded the exit, last "
        f"by tool call {last['tool_call_id']} on {last['component']} at {last['ts']} "
        f"({last['basis']})",
        base.signals,
        preceding,
    )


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


def _subject_uid(events: list[dict[str, Any]]) -> int | None:
    for e in events:
        if e.get("operation") == "monitor_start" and isinstance(e.get("subject_uid"), int):
            return int(e["subject_uid"])
    return None


def _is_self_or_ancestor(sender: Process, target: Process) -> bool:
    cur: Process | None = target
    seen: set[int] = set()
    while cur is not None and id(cur) not in seen:
        if cur is sender:
            return True
        seen.add(id(cur))
        cur = cur.parent
    return False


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
    subject_uid = _subject_uid(events)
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
        relation = "external"
        if sent_by_process and isinstance(ev.get("pid"), int):
            sender = table.at(int(ev["pid"]), ts)
            actor = table.actor_of(sender, ts)
            sender_kind, tool_call_id = actor.kind, actor.tool_call_id
            if actor.kind == "tool_call":
                relation = "tool_call"
            elif (
                subject_uid is not None
                and ev.get("uid") == subject_uid
                and _is_self_or_ancestor(sender, target)
            ):
                relation = "own"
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
                "sender_relation": relation,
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
    external = [s for s in counted if s["sender_relation"] == "external"]
    if external:
        senders = sorted({f"{s['sender_actor']}:{s['sender_pid']}" for s in external})
        return CrashCause(
            "external",
            f"signal ({CRASH_RULE}): {len(external)} signal(s) from outside the tool calls and "
            f"the harness ended a process outside the tool calls (senders {', '.join(senders)})",
            counted,
            external_signal=True,
        )
    if counted:
        senders = sorted({f"own:{s['sender_pid']}" for s in counted})
        return CrashCause(
            "external",
            f"signal ({CRASH_RULE}): only the harness's own signals ended processes outside "
            f"the tool calls (senders {', '.join(senders)})",
            counted,
        )
    return CrashCause(
        "external",
        f"signal ({CRASH_RULE}): no signal ended a process outside the tool calls before the "
        "cut-off",
        [],
    )
