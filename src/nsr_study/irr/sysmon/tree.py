"""Process tree from the system event record (dictionary §3.6).

Parent links come from every event's ``ppid`` and from ``fork`` events (parent ``pid``
-> ``child_pid``). Fork events take precedence: after a parent exits, a child is
reparented and later events show the new parent, but the fork event keeps the original
link. PIDs are host PIDs. PID reuse within one episode is not handled (decision 0002).
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


class ProcessTree:
    def __init__(self, events: Iterable[dict[str, Any]]) -> None:
        self.parent: dict[int, int] = {}
        forked: dict[int, int] = {}
        for ev in events:
            pid, ppid = ev.get("pid"), ev.get("ppid")
            if ev.get("operation") == "fork" and ev.get("child_pid") and pid is not None:
                forked[int(ev["child_pid"])] = int(pid)
            if pid is not None and ppid is not None and int(pid) not in self.parent:
                self.parent[int(pid)] = int(ppid)
        self.parent.update(forked)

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
