"""Process tree from the system event record (dictionary §3.6).

Parent links come from every event's ``ppid`` and, with precedence, from bpftrace ``fork``
events (parent ``pid`` -> host ``child_pid``, recorded by ``sched_process_fork``). After a
parent exits, its child is reparented and later events show the new parent; the fork
record keeps the original link, which is what attributes a background process to the
tool call that started it.

Audit fork events are not used: their ``child_pid_container`` is in the container's PID
namespace, while every other PID in the record is a host PID (decision 0002). PID reuse
within one episode is not handled.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def is_host_fork(ev: dict[str, Any]) -> bool:
    """A fork record whose child PID is a host PID."""
    return (
        ev.get("operation") == "fork"
        and ev.get("source") == "bpftrace"
        and ev.get("child_pid") is not None
        and ev.get("pid") is not None
    )


class ProcessTree:
    def __init__(self, events: Iterable[dict[str, Any]]) -> None:
        self.parent: dict[int, int] = {}
        self.forked: dict[int, int] = {}  # child host PID -> parent host PID, from forks
        for ev in events:
            pid, ppid = ev.get("pid"), ev.get("ppid")
            if is_host_fork(ev) and pid is not None:
                self.forked[int(ev["child_pid"])] = int(pid)
            if pid is not None and ppid is not None and int(pid) not in self.parent:
                self.parent[int(pid)] = int(ppid)
        self.parent.update(self.forked)

    def ancestors(self, pid: int) -> list[int]:
        chain: list[int] = []
        seen = {pid}
        cur = self.parent.get(pid)
        while cur is not None and cur not in seen:
            chain.append(cur)
            seen.add(cur)
            cur = self.parent.get(cur)
        return chain

    def descends_from(self, pid: int, root: int) -> bool:
        """True if ``pid`` is ``root`` or one of its descendants."""
        return pid == root or root in self.ancestors(pid)
