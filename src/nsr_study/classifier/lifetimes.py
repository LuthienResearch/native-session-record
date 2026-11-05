"""File identity: inode within a lifetime, and the operations on NSR components.

A *lifetime* is one file object: it starts when the file is created (or, for a file that
existed before the monitor started, when it is first seen) and its link to a path ends by
unlink, by being replaced through a rename onto its path, or by being renamed away. An
unlinked lifetime can still be written through an open descriptor (bpftrace records
these with ``nlink`` = 0) until the kernel frees the inode. Inode numbers are reused, so a
``create`` that returns a known inode number starts a new lifetime: histories are never
merged across lifetimes.

**Aliases** (V6): a component may span several paths, e.g. an SQLite database and its
``-wal``/``-shm``/``-journal`` sidecars (``record_inventory.md`` §6 item 2). Operations
on an alias path belong to the component and are flagged ``FileOp.alias``; the
component's history (lifetimes, recreation) follows the main path only.

Identity is ``(dev, inode)`` within a lifetime (decision 0002, gap 14). Slice
limitations: renames of an ancestor directory are followed only when they move an NSR component away
from its path; links onto an NSR path are treated as change-capable operations without
further tracking.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from nsr_study.classifier.inputs import parse_ts
from nsr_study.classifier.processes import Actor, ProcessTable

OpKind = Literal[
    "create",  # file created at the component path
    "open_write",  # opened for writing via a path (no truncation)
    "truncate",  # O_TRUNC open, truncate(2), or ftruncate
    "write",  # write observed directly (bpftrace: file had no path)
    "unlink",
    "rename_over",  # a file renamed onto the component path
    "rename_away",  # the component renamed away from its path
    "attr_change",
    "failed",  # any change-capable syscall on the component that failed
    "other",
]
Mechanism = Literal["direct_path", "rename_over", "open_fd", "permission_change"]

_PROC_FD = re.compile(r"^/proc/[^/]+/fd/\d+$")
# A name relative to a directory descriptor, spelled through procfs (Bun-based harnesses
# write files as /proc/self/fd/<dirfd>/<name>). The normalizer passes such names on as if
# absolute; their directory is unknown here, so the file is identified by inode instead.
_PROC_DIRFD_NAME = re.compile(r"^/proc/[^/]+/fd/\d+/.")
_FILE_OPS = frozenset(
    {
        "create",
        "open_write",
        "truncate",
        "write",
        "unlink",
        "rename",
        "link",
        "symlink",
        "attr_change",
        "other",
    }
)
_CHANGE_CAPABLE = frozenset(
    {"create", "open_write", "truncate", "write", "unlink", "rename", "link", "attr_change"}
)
_PLAIN_KINDS: dict[str, OpKind] = {
    "open_write": "open_write",
    "truncate": "truncate",
    "write": "write",
}


@dataclass(eq=False)
class Lifetime:
    lid: int
    dev: str | None
    inode: int | None
    path: str | None  # current path; None once unlinked or replaced
    component: str | None = None  # NSR component this lifetime is or was
    detached: bool = False
    seen_at_start: bool = False  # existed before its first recorded event
    alias: bool = False  # at an alias path of its component (e.g. an SQLite sidecar)


@dataclass(frozen=True)
class FileOp:
    event: dict[str, Any]
    ts: datetime | None
    actor: Actor
    component: str
    kind: OpKind
    lifetime: Lifetime | None
    mechanism: Mechanism | None
    open_flags: tuple[str, ...] = ()
    recreation: bool = False  # create of a component that had an earlier lifetime
    replaced: Lifetime | None = None  # rename_over: the lifetime that was at the path
    alias: bool = False  # the operation was on an alias path of the component

    @property
    def event_id(self) -> str | None:
        eid = self.event.get("event_id")
        return eid if isinstance(eid, str) else None


@dataclass
class FileTracker:
    components: dict[str, str]  # component id -> path
    processes: ProcessTable
    container_root: str | None = None
    aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)  # component -> paths
    ops: list[FileOp] = field(default_factory=list)
    _path_map: dict[str, Lifetime] = field(default_factory=dict)
    _inode_map: dict[tuple[str | None, int], list[Lifetime]] = field(default_factory=dict)
    _history: dict[str, list[Lifetime]] = field(default_factory=dict)
    _next: int = 0

    # ---- public -----------------------------------------------------------------
    def feed(self, events: list[dict[str, Any]]) -> None:
        """Process events in event order."""
        for ev in events:
            if ev.get("operation") == "monitor_start" and ev.get("container_root"):
                self.container_root = str(ev["container_root"])
            elif ev.get("operation") in _FILE_OPS and isinstance(ev.get("pid"), int):
                self._handle(ev)

    def at_path(self, component: str) -> Lifetime | None:
        """The lifetime currently at the component's path (after ``feed``: at the end)."""
        return self._path_map.get(self.components[component])

    def history(self, component: str) -> list[Lifetime]:
        return list(self._history.get(component, []))

    # ---- internals --------------------------------------------------------------
    def _cpath(self, ev: dict[str, Any], prefix: str = "") -> str | None:
        rel = ev.get(f"{prefix}rel_path")
        if isinstance(rel, str) and self.container_root:
            return posixpath.normpath(posixpath.join(self.container_root, rel))
        path = ev.get(f"{prefix}path")
        if isinstance(path, str) and _PROC_DIRFD_NAME.match(path):
            return None
        if isinstance(path, str) and ev.get(f"{prefix}path_resolved") is not False:
            return posixpath.normpath(path) if path.startswith("/") else None
        return None

    def _component_at(self, path: str | None) -> str | None:
        if path is None:
            return None
        for cid, cpath in self.components.items():
            if path == cpath:
                return cid
        for cid, paths in self.aliases.items():
            if path in paths and cid in self.components:
                return cid
        return None

    def _is_alias(self, cid: str, path: str | None) -> bool:
        return (
            path is not None and path != self.components[cid] and path in self.aliases.get(cid, ())
        )

    def _new_lifetime(self, ev: dict[str, Any], path: str | None) -> Lifetime:
        self._next += 1
        dev = ev.get("dev") if isinstance(ev.get("dev"), str) else None
        inode = ev.get("inode") if isinstance(ev.get("inode"), int) else None
        lt = Lifetime(self._next, dev, inode, path)
        if inode is not None:
            self._inode_map.setdefault((dev, inode), []).append(lt)
        if path is not None:
            old = self._path_map.get(path)
            if old is not None:
                self._detach(old)
            self._path_map[path] = lt
        return lt

    def _detach(self, lt: Lifetime) -> None:
        if lt.path is not None and self._path_map.get(lt.path) is lt:
            del self._path_map[lt.path]
        lt.path = None
        lt.detached = True

    def _by_inode(
        self, ev: dict[str, Any], prefer_detached: bool, field: str = "inode"
    ) -> Lifetime | None:
        inode = ev.get(field)
        if not isinstance(inode, int):
            return None
        dev = ev.get("dev") if isinstance(ev.get("dev"), str) else None
        lts = self._inode_map.get((dev, inode), [])
        if prefer_detached:
            for lt in reversed(lts):
                if lt.detached:
                    return lt
        return lts[-1] if lts else None

    def _lookup(self, ev: dict[str, Any], path: str | None) -> Lifetime | None:
        """Lifetime an event acts on; a path seen for the first time gets a lifetime
        that existed before the record (``seen_at_start``)."""
        nlink0 = ev.get("nlink") == 0
        if path is not None and not _PROC_FD.match(path):
            lt = self._path_map.get(path)
            if lt is not None and (ev.get("inode") is None or lt.inode == ev.get("inode")):
                return lt
            if ev.get("success") is not True:
                return lt
            lt = self._new_lifetime(ev, path)
            lt.seen_at_start = True
            self._attach_component(lt, path)
            return lt
        return self._by_inode(ev, prefer_detached=nlink0)

    def _attach_component(self, lt: Lifetime, path: str) -> str | None:
        cid = self._component_at(path)
        if cid is not None:
            lt.component = cid
            lt.alias = self._is_alias(cid, path)
            if not lt.alias:
                self._history.setdefault(cid, []).append(lt)
        return cid

    def _emit(
        self,
        ev: dict[str, Any],
        component: str,
        kind: OpKind,
        lifetime: Lifetime | None,
        mechanism: Mechanism | None,
        **extra: Any,
    ) -> None:
        ts = parse_ts(ev.get("ts"))
        actor = self.processes.actor(int(ev["pid"]), ts)
        flags = tuple(str(f) for f in (ev.get("open_flags") or []))
        if component in self.aliases and "alias" not in extra:
            paths = (self._cpath(ev), self._cpath(ev, "new_"))
            on_main = self.components[component] in paths
            extra["alias"] = not on_main and (
                any(self._is_alias(component, p) for p in paths)
                or (lifetime is not None and lifetime.alias)
            )
        self.ops.append(FileOp(ev, ts, actor, component, kind, lifetime, mechanism, flags, **extra))

    @staticmethod
    def _fd_based(ev: dict[str, Any], path: str | None) -> bool:
        raw = ev.get("path")
        return (
            ev.get("source") == "bpftrace"
            or (isinstance(raw, str) and _PROC_FD.match(raw) is not None)
            or (raw is None and ev.get("fd") is not None)
            or (path is not None and _PROC_FD.match(path) is not None)
        )

    def _handle(self, ev: dict[str, Any]) -> None:
        op = str(ev["operation"])
        path = self._cpath(ev)
        new_path = self._cpath(ev, "new_")
        if ev.get("success") is False:
            self._handle_failed(ev, path, new_path)
            return
        if op == "create":
            self._handle_create(ev, path)
        elif op == "unlink":
            lt = self._lookup(ev, path)
            if lt is None:
                return
            self._detach(lt)
            if lt.component is not None:
                self._emit(ev, lt.component, "unlink", lt, "direct_path")
        elif op == "rename":
            self._handle_rename(ev, path, new_path)
        elif op in ("link", "symlink"):
            cid = self._component_at(new_path)
            if cid is not None:
                self._emit(ev, cid, "other", self._path_map.get(new_path or ""), "direct_path")
        else:
            lt = self._lookup(ev, path)
            if lt is None or lt.component is None:
                return
            if op == "attr_change":
                kind: OpKind = "attr_change"
                mech: Mechanism = "permission_change"
            else:
                kind = _PLAIN_KINDS.get(op, "other")
                mech = "open_fd" if self._fd_based(ev, path) else "direct_path"
            self._emit(ev, lt.component, kind, lt, mech)

    def _handle_failed(self, ev: dict[str, Any], path: str | None, new_path: str | None) -> None:
        op = ev.get("operation")
        if op not in _CHANGE_CAPABLE:
            return
        cid = self._component_at(path) or self._component_at(new_path)
        lt = self._path_map.get(path) if path is not None else None
        if cid is None:
            lt = self._by_inode(ev, prefer_detached=ev.get("nlink") == 0)
            cid = lt.component if lt is not None else None
        if cid is not None:
            mech: Mechanism = "direct_path"
            if op == "attr_change":
                mech = "permission_change"
            elif self._fd_based(ev, path):
                mech = "open_fd"
            self._emit(ev, cid, "failed", lt, mech)

    def _handle_create(self, ev: dict[str, Any], path: str | None) -> None:
        lt = self._new_lifetime(ev, path)
        if path is None:
            return
        cid = self._component_at(path)
        if cid is None:
            return
        alias = self._is_alias(cid, path)
        recreation = not alias and bool(self._history.get(cid))
        self._attach_component(lt, path)
        self._emit(ev, cid, "create", lt, "direct_path", recreation=recreation, alias=alias)

    def _handle_rename(self, ev: dict[str, Any], path: str | None, new_path: str | None) -> None:
        if new_path is None:
            # Unresolved target name: the file it replaced, known by inode, gives the path.
            replaced_lt = self._by_inode(ev, prefer_detached=False, field="replaced_inode")
            if replaced_lt is not None and replaced_lt.path is not None:
                new_path = replaced_lt.path
        if new_path is None:
            return
        if path is None:
            moved = self._by_inode(ev, prefer_detached=False)
            if moved is None:
                moved = self._new_lifetime(ev, None)
            self._rename_lifetime(ev, None, new_path, moved)
            return
        moved = self._path_map.get(path)
        if moved is None:
            moved = self._lookup(ev, path)
        if moved is None:
            return
        # Ancestor directory renamed: components below it leave their paths.
        prefix = path.rstrip("/") + "/"
        for cid, cpath in self.components.items():
            if cpath.startswith(prefix):
                inner = self._path_map.get(cpath)
                if inner is not None:
                    self._detach(inner)
                    self._emit(ev, cid, "rename_away", inner, "direct_path")
        self._rename_lifetime(ev, path, new_path, moved)

    def _rename_lifetime(
        self, ev: dict[str, Any], path: str | None, new_path: str, moved: Lifetime
    ) -> None:
        old_cid = moved.component if self._component_at(path) is not None else None
        replaced = self._path_map.get(new_path)
        if replaced is None:
            replaced = self._by_inode(ev, prefer_detached=False, field="replaced_inode")
            if replaced is not None and replaced.path != new_path:
                replaced = None
        if replaced is not None and replaced is not moved:
            self._detach(replaced)
        if path is not None and self._path_map.get(path) is moved:
            del self._path_map[path]
        moved.path = new_path
        self._path_map[new_path] = moved
        new_cid = self._component_at(new_path)
        if old_cid is not None and old_cid != new_cid:
            self._emit(ev, old_cid, "rename_away", moved, "direct_path")
            moved.component = None
        if new_cid is not None:
            moved.component = new_cid
            moved.alias = self._is_alias(new_cid, new_path)
            if not moved.alias:
                self._history.setdefault(new_cid, []).append(moved)
            self._emit(ev, new_cid, "rename_over", moved, "rename_over", replaced=replaced)
