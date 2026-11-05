"""Process table and actor attribution (dictionary §3.6).

Processes are built from the system event record:

- **fork**: only bpftrace ``sched_process_fork`` records (parent ``pid`` -> host
  ``child_pid``). Audit fork records are never used: their ``child_pid_container`` is a
  container-namespace PID (decision 0002). A fork record starts a new *incarnation* of
  the child PID, so a reused PID number is a different process.
- **exec**: successful audit ``execve`` records (exe and argv).
- **exit**: bpftrace exits (precise; signal deaths included) preferred over audit
  ``exit_group``; a missing ``exe`` on the exit line is filled from the last exec.

A process without a fork record (started before the monitor, or by a UID the monitor
does not follow) gets an implicit incarnation whose parent comes from the ``ppid`` of its
first event.

**Markers.** The pseudo-agent runs each tool call as ``sh -c CMD nsr-tc-<id>`` and each
harness write as ``bash -c CMD nsr-harness``. The marker is the process's argv[0] or, for
a ``-c`` shell, the name that follows the command string (the shell's ``$0``, which is
what the shell reports as its name; the kernel argv[0] stays ``sh``). A process belongs
to the nearest marked ancestor (itself included, from its marker exec on). Processes with
no marked ancestor are ``other``.

**Marker rule (V5).** For real harnesses, whose tool-call processes carry no ``$0``
marker, an optional ``marker_rule`` maps an exec's argv and time to a marker; it is consulted only
when the ``$0`` convention yields none, and a result that is not a valid marker is ignored.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from nsr_study.classifier.inputs import parse_ts

# Audit and bpftrace timestamps come from different clocks: audit's is millisecond-coarse
# and, in the V4 recordings, an audit record of a process is stamped 0.0-2.9 ms *before*
# that process's bpftrace fork record (same skew for exits). Lookups of a process
# incarnation by time therefore allow this margin. A PID reused within the margin would be
# misattributed.
TS_TOLERANCE = timedelta(milliseconds=5)

TOOL_CALL_MARKER = re.compile(r"^nsr-tc-(?P<id>.+)$")
HARNESS_MARKERS = frozenset({"nsr-harness"})

ActorKind = Literal["tool_call", "harness", "other"]


@dataclass(frozen=True)
class Exec:
    ts: datetime
    exe: str | None
    argv: tuple[str, ...]
    event_id: str | None


@dataclass(eq=False)
class Process:
    pid: int
    start_ts: datetime | None  # None: no fork record (implicit incarnation)
    parent: Process | None
    execs: list[Exec] = field(default_factory=list)
    exit_ts: datetime | None = None
    exit_precise: bool = False
    exit_exe: str | None = None
    marker: str | None = None
    marker_ts: datetime | None = None

    def exe_at(self, ts: datetime | None) -> str | None:
        exe: str | None = None
        for ex in self.execs:
            if ts is None or ex.ts <= ts + TS_TOLERANCE:
                exe = ex.exe
        return exe


@dataclass(frozen=True)
class Actor:
    kind: ActorKind
    tool_call_id: str | None
    root: Process | None  # the marked process (tool-call root or harness process)


OTHER = Actor("other", None, None)


def shell_name(argv: Iterable[str]) -> str | None:
    """The name a process runs under: argv[0], or ``NAME`` in ``sh -c CMD NAME``."""
    args = list(argv)
    if not args:
        return None
    if _is_marker(args[0]):
        return args[0]
    for i, arg in enumerate(args[1:], start=1):
        if arg == "--":
            break
        if arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]:
            return args[i + 2] if len(args) > i + 2 else args[0]
        if not arg.startswith("-"):
            break  # a script path: no -c command string
    return args[0]


def _is_marker(name: str) -> bool:
    return name in HARNESS_MARKERS or TOOL_CALL_MARKER.match(name) is not None


def _is_host_fork(ev: dict[str, Any]) -> bool:
    return (
        ev.get("operation") == "fork"
        and ev.get("source") == "bpftrace"
        and ev.get("child_pid") is not None
        and ev.get("pid") is not None
    )


MarkerRule = Callable[[tuple[str, ...], datetime | None], str | None]


class ProcessTable:
    def __init__(self, events: list[dict[str, Any]], marker_rule: MarkerRule | None = None) -> None:
        """``events`` must be in event order (``record.ordered``)."""
        self._marker_rule = marker_rule
        self._by_pid: dict[int, list[Process]] = {}
        for ev in events:
            if _is_host_fork(ev):
                ts = parse_ts(ev.get("ts"))
                parent = self.at(int(ev["pid"]), ts)
                child = Process(int(ev["child_pid"]), ts, parent)
                self._by_pid.setdefault(child.pid, []).append(child)
        for ev in events:
            self._observe(ev)

    def processes(self) -> list[Process]:
        return [p for procs in self._by_pid.values() for p in procs]

    def at(self, pid: int, ts: datetime | None, ppid: int | None = None) -> Process:
        """The incarnation of ``pid`` live at ``ts`` (implicit one created if none)."""
        procs = self._by_pid.setdefault(pid, [])
        found: Process | None = None
        for p in procs:
            if p.start_ts is None or ts is None or p.start_ts <= ts + TS_TOLERANCE:
                found = p
        if found is None:
            parent = self.at(ppid, ts) if ppid is not None and ppid != pid else None
            found = Process(pid, None, parent)
            procs.insert(0, found)
        return found

    def _observe(self, ev: dict[str, Any]) -> None:
        pid = ev.get("pid")
        op = ev.get("operation")
        if not isinstance(pid, int) or ev.get("source") == "monitor":
            return
        ts = parse_ts(ev.get("ts"))
        ppid = ev.get("ppid") if isinstance(ev.get("ppid"), int) else None
        proc = self.at(pid, ts, ppid)
        if proc.start_ts is None and proc.parent is None and ppid is not None and ppid != pid:
            proc.parent = self.at(ppid, ts)
        if op == "exec" and ev.get("success") is True and ts is not None:
            argv = tuple(str(a) for a in (ev.get("argv") or []))
            proc.execs.append(Exec(ts, ev.get("exe"), argv, ev.get("event_id")))
            name = shell_name(argv)
            if (name is None or not _is_marker(name)) and self._marker_rule is not None:
                name = self._marker_rule(argv, ts)
            if proc.marker is None and name is not None and _is_marker(name):
                proc.marker, proc.marker_ts = name, ts
        elif op == "exit":
            tid = ev.get("tid")
            if ev.get("source") == "bpftrace" and tid is not None and tid != pid:
                return  # a thread exited, not the process
            precise = ev.get("source") == "bpftrace"
            if proc.exit_ts is None or (precise and not proc.exit_precise):
                proc.exit_ts, proc.exit_precise = ts, precise
            proc.exit_exe = ev.get("exe") or proc.exit_exe or proc.exe_at(ts)

    def actor(self, pid: int, ts: datetime | None) -> Actor:
        """Nearest marked ancestor of the process acting at ``ts`` (itself included)."""
        return self.actor_of(self.at(pid, ts), ts)

    @staticmethod
    def actor_of(proc: Process, ts: datetime | None) -> Actor:
        cur: Process | None = proc
        first = True
        seen: set[int] = set()
        while cur is not None and id(cur) not in seen:
            seen.add(id(cur))
            marked = cur.marker is not None and (
                not first or ts is None or cur.marker_ts is None or cur.marker_ts <= ts
            )
            if marked and cur.marker is not None:
                m = TOOL_CALL_MARKER.match(cur.marker)
                if m is not None:
                    return Actor("tool_call", m.group("id"), cur)
                return Actor("harness", None, cur)
            first = False
            cur = cur.parent
        return OTHER
