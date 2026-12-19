"""Normalize audit and bpftrace events into system event record lines (dictionary §1.9).

One normalized event is a flat JSON object. Every event has the dictionary §1.9 fields
(``event_id``, ``ts``, ``pid``, ``ppid``, ``exe``, ``uid``, ``syscall``, ``path``,
``inode``, ``fd``; null when not applicable) plus ``operation``, ``source``,
``source_seq``, ``success``, ``comm``, ``rel_path``, ``dev``. Operation-specific fields
are listed in ``infra/irr/sysmon/README.md``.

PIDs are host PIDs (initial PID namespace), from both sources. Paths are as the acting
process named them, made absolute with its working directory: container paths for
container processes, host paths for host processes (the monitor canary). ``rel_path`` is
the path relative to the watched directory, whichever view the path was in.

Pure apart from the optional ``exe_lookup`` callable; testable without root.
"""

from __future__ import annotations

import os
import posixpath
import re
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from nsr_study.irr.sysmon.audit import AuditEvent, AuditRecord
from nsr_study.irr.sysmon.bpf import BpfEvent
from nsr_study.irr.sysmon.syscalls import (
    AT_FDCWD,
    AT_REMOVEDIR,
    CLONE_THREAD,
    O_CREAT,
    O_TRUNC,
    open_flag_names,
    syscall_name,
)

FORMAT_VERSION = 1

# Fields present (possibly null) on every event, in this order.
COMMON_FIELDS = (
    "event_id",
    "ts",
    "source",
    "source_seq",
    "operation",
    "syscall",
    "success",
    "pid",
    "ppid",
    "uid",
    "exe",
    "comm",
    "path",
    "rel_path",
    "inode",
    "dev",
    "fd",
)

# signal_generate's ``result`` (include/trace/events/signal.h, enum trace_signal_result).
SIGNAL_RESULTS = {
    0: "delivered",
    1: "ignored",
    2: "already_pending",
    3: "overflow_fail",
    4: "lose_info",
}

_OPEN = {"open", "openat", "openat2", "creat", "open_by_handle_at"}
_TRUNCATE = {"truncate", "truncate64", "ftruncate", "ftruncate64"}
_UNLINK = {"unlink", "unlinkat"}
_RENAME = {"rename", "renameat", "renameat2"}
_LINK = {"link", "linkat"}
_SYMLINK = {"symlink", "symlinkat"}
_MKDIR = {"mkdir", "mkdirat"}
_MKNOD = {"mknod", "mknodat"}
_CHMOD = {"chmod", "fchmod", "fchmodat", "fchmodat2"}
_ATTR = _CHMOD | {
    "chown",
    "fchown",
    "lchown",
    "fchownat",
    "chown32",
    "fchown32",
    "lchown32",
    "setxattr",
    "lsetxattr",
    "fsetxattr",
    "setxattrat",
    "removexattr",
    "lremovexattr",
    "fremovexattr",
    "removexattrat",
    "utime",
    "utimes",
    "utimensat",
    "futimesat",
}
_EXEC = {"execve", "execveat"}
_FORK = {"clone", "clone3", "fork", "vfork"}
_EXIT = {"exit", "exit_group"}

# Syscalls whose first path is relative to a directory descriptor, and which argument
# holds it (index into a0..a3); the second path's dirfd for two-path syscalls.
_DIRFD_ARG = {
    "openat": 0,
    "openat2": 0,
    "mkdirat": 0,
    "mknodat": 0,
    "fchownat": 0,
    "futimesat": 0,
    "unlinkat": 0,
    "renameat": 0,
    "renameat2": 0,
    "linkat": 0,
    "fchmodat": 0,
    "fchmodat2": 0,
    "utimensat": 0,
    "execveat": 0,
    "setxattrat": 0,
    "removexattrat": 0,
}
_NEW_DIRFD_ARG = {"renameat": 2, "renameat2": 2, "linkat": 2, "symlinkat": 1}
# Syscalls whose a0 is a file descriptor (no path).
_FD_ARG0 = {"ftruncate", "ftruncate64", "fchmod", "fchown", "fchown32", "fsetxattr"}
_FD_ARG0 |= {"fremovexattr", "fallocate", "write"}


def iso_utc_ns(ns: int) -> str:
    """UTC ISO 8601 with microseconds (dictionary §10) from nanoseconds since the epoch."""
    sec, rem = divmod(ns, 1_000_000_000)
    dt = datetime.fromtimestamp(sec, UTC).replace(microsecond=rem // 1000)
    return dt.isoformat(timespec="microseconds")


def _hexint(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value, 16)
    except ValueError:
        return None


def _int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _signed32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x80000000 else value


def _audit_dev(value: str | None) -> str | None:
    """PATH ``dev=fd:01`` (hex major:minor) -> ``253:1``."""
    if not value or ":" not in value:
        return None
    major, minor = value.split(":", 1)
    try:
        return f"{int(major, 16)}:{int(minor, 16)}"
    except ValueError:
        return None


def _is_dir_mode(mode: str | None) -> bool:
    return mode is not None and len(mode) >= 2 and mode.startswith("04")


def new_event_id() -> str:
    return str(uuid.uuid4())


_PROC_DIRFD_NAME = re.compile(r"^/proc/(?:self|thread-self|\d+)/fd/\d+/[^/]")


class Normalizer:
    """Stateful converter: keeps a PID -> executable cache and a directory-inode map."""

    def __init__(
        self,
        *,
        watch_dir: str,
        container_root: str | None,
        key: str,
        exe_lookup: Callable[[int], str | None] | None = None,
        new_id: Callable[[], str] = new_event_id,
        now_ns: Callable[[], int] | None = None,
        shared_process_prefix: str | None = None,
    ) -> None:
        self.watch_dir = posixpath.normpath(watch_dir)
        self.shared_process_prefix = shared_process_prefix
        self.container_root = posixpath.normpath(container_root) if container_root else None
        self.key = key
        self._exe_lookup = exe_lookup
        self._new_id = new_id
        self._now_ns = now_ns or time.time_ns
        self._exe: dict[int, str] = {}
        # (dev, inode) of directories under the watch -> path relative to the watch root.
        self._dirs: dict[tuple[str | None, int], str] = {}
        self._bpf_seq = 0

    # ------------------------------------------------------------------ directories

    def add_dir(self, dev: str | None, inode: int, rel: str) -> None:
        self._dirs[(dev, inode)] = rel

    def scan_dirs(self) -> int:
        """Record every existing directory under the watch (for dirfd-relative names)."""
        count = 0
        for root, dirnames, _ in os.walk(self.watch_dir):
            for d in [root, *(os.path.join(root, n) for n in dirnames)]:
                try:
                    st = os.lstat(d)
                except OSError:
                    continue
                rel = os.path.relpath(d, self.watch_dir)
                self.add_dir(f"{os.major(st.st_dev)}:{os.minor(st.st_dev)}", st.st_ino, rel)
                count += 1
        return count

    def rel_path(self, path: str | None) -> str | None:
        if path is None or not path.startswith("/"):
            return None
        for root in (self.container_root, self.watch_dir):
            if root is None:
                continue
            if path == root:
                return "."
            if path.startswith(root.rstrip("/") + "/"):
                return path[len(root.rstrip("/")) + 1 :]
        return None

    # ------------------------------------------------------------------ helpers

    def _base(self, source: str, operation: str) -> dict[str, Any]:
        ev: dict[str, Any] = dict.fromkeys(COMMON_FIELDS)
        ev["event_id"] = self._new_id()
        ev["source"] = source
        ev["operation"] = operation
        return ev

    def _exe_for(self, pid: int) -> str | None:
        exe = self._exe.get(pid)
        if exe is None and self._exe_lookup is not None:
            exe = self._exe_lookup(pid)
        return exe

    # ------------------------------------------------------------------ monitor

    def monitor_event(self, operation: str, **fields: Any) -> dict[str, Any]:
        ev = self._base("monitor", operation)
        ev["ts"] = iso_utc_ns(self._now_ns())
        ev["pid"] = os.getpid()
        ev.update(fields)
        return ev

    # ------------------------------------------------------------------ bpftrace

    def bpf_event(self, bev: BpfEvent, wall_offset_ns: int) -> dict[str, Any]:
        """Normalize a bpftrace event. ``wall_offset_ns`` = realtime - monotonic."""
        ev = self._base("bpftrace", bev.op)
        self._bpf_seq += 1
        ev["ts"] = iso_utc_ns(bev.mono_ns + wall_offset_ns)
        ev["source_seq"] = self._bpf_seq
        ev["success"] = True  # reported only after the operation completed
        ev["pid"] = bev.pid
        ev["ppid"] = bev.ppid
        ev["uid"] = bev.uid
        ev["exe"] = self._exe_for(bev.pid)
        ev["comm"] = bev.comm
        ev["tid"] = bev.tid
        if bev.op == "exit":
            # Kernel wait status: signal in the low 7 bits, else exit status << 8.
            signal = bev.value & 0x7F
            ev["wait_status"] = bev.value
            ev["exit_signal"] = signal or None
            ev["exit_status"] = None if signal else (bev.value >> 8) & 0xFF
            ev["core_dumped"] = bool(bev.value & 0x80) if signal else False
            return ev
        if bev.op == "fork":
            # Host PID of the new task (sched_process_fork); the event's pid is the parent.
            ev["child_pid"] = bev.value
            return ev
        if bev.op == "signal":
            # signal_generate (R4): pid/ppid/uid/comm/exe are the sender's.
            ev["target_pid"] = bev.target_pid
            ev["signal"] = bev.value
            ev["signal_code"] = bev.code
            ev["signal_group"] = bev.group
            ev["signal_result"] = SIGNAL_RESULTS.get(bev.result or 0, str(bev.result))
            return ev
        ev["inode"] = bev.inode
        ev["dev"] = bev.dev
        ev["fd"] = bev.fd
        ev["nlink"] = 0
        if bev.op == "write":
            ev["bytes"] = bev.value
        else:
            ev["length"] = bev.value
        return ev

    # ------------------------------------------------------------------ audit

    def audit_event(self, aev: AuditEvent) -> dict[str, Any] | None:
        """Normalize an audit event carrying this monitor's key; None otherwise.

        With ``shared_process_prefix`` (parallel monitors, decision 0002 revision 5), a
        process event (exec, fork, exit_group) carrying any key with that prefix is also
        normalized: the audit filter stops at the first matching rule, so a subject-UID
        process event carries the key of whichever monitor's process rules come first. The
        monitor then keeps it only for the episode's own tasks (``host.EpisodeScope``)."""
        sc = aev.first("SYSCALL")
        if sc is None:
            return None
        f = sc.fields
        arch = f.get("arch")
        number = _int(f.get("syscall"))
        name = syscall_name(arch, number) if number is not None else None
        if self.key not in aev.keys:
            shared = self.shared_process_prefix
            if not (
                shared is not None
                and any(k.startswith(shared) for k in aev.keys)
                and (name in _EXEC or name in _FORK or name in _EXIT)
            ):
                return None
        args = [_hexint(f.get(f"a{i}")) for i in range(4)]
        cwd_rec = aev.first("CWD")
        cwd = cwd_rec.text("cwd") if cwd_rec is not None else None
        pid = _int(f.get("pid"))
        exe = sc.text("exe")
        if pid is not None and exe is not None:
            self._exe[pid] = exe

        op = self._operation(name or "", aev, args)
        ev = self._base("audit", op)
        ev["ts"] = iso_utc_ns(aev.sec * 1_000_000_000 + aev.ms * 1_000_000)
        ev["source_seq"] = aev.serial
        ev["syscall"] = name
        success = f.get("success")
        ev["success"] = None if success is None else success == "yes"
        ev["syscall_exit"] = _int(f.get("exit"))
        ev["pid"] = pid
        ev["ppid"] = _int(f.get("ppid"))
        ev["uid"] = _int(f.get("uid"))
        ev["euid"] = _int(f.get("euid"))
        auid = _int(f.get("auid"))
        ev["auid"] = None if auid in (None, 4294967295) else auid
        ev["exe"] = exe
        ev["comm"] = sc.text("comm")
        ev["cwd"] = cwd
        if name in _FD_ARG0 and args[0] is not None:
            ev["fd"] = _signed32(args[0])

        if op == "exec":
            self._fill_exec(ev, aev, cwd, name or "", args)
        elif op == "fork":
            # clone()'s return value is the child's PID in the caller's PID namespace (the
            # container's), not a host PID: kept under its own name and not used for the
            # process tree. Host-PID parent links come from bpftrace `fork` events.
            child = ev["syscall_exit"]
            ev["child_pid_container"] = child if child is not None and child > 0 else None
            if name == "clone" and args[0] is not None:
                ev["is_thread"] = bool(args[0] & CLONE_THREAD)
            elif name in ("fork", "vfork"):
                ev["is_thread"] = False
            else:
                ev["is_thread"] = None  # clone3: flags are in a struct, not an argument
        elif op == "exit":
            ev["exit_status"] = _signed32(args[0]) if args[0] is not None else None
        else:
            self._fill_file(ev, op, aev, cwd, name or "", args)
        return ev

    def _operation(self, name: str, aev: AuditEvent, args: list[int | None]) -> str:
        if name in _OPEN:
            if any(p.fields.get("nametype") == "CREATE" for p in aev.all("PATH")):
                return "create"
            flags = self._open_flags(name, aev, args)
            if flags is not None and flags & O_TRUNC:
                return "truncate"
            return "open_write"
        if name in _TRUNCATE:
            return "truncate"
        if name in _UNLINK:
            if name == "unlinkat" and args[2] is not None and args[2] & AT_REMOVEDIR:
                return "rmdir"
            return "unlink"
        if name == "rmdir":
            return "rmdir"
        if name in _RENAME:
            return "rename"
        if name in _LINK:
            return "link"
        if name in _SYMLINK:
            return "symlink"
        if name in _MKDIR:
            return "mkdir"
        if name in _MKNOD:
            return "create"
        if name in _ATTR:
            return "attr_change"
        if name in _EXEC:
            return "exec"
        if name in _FORK:
            return "fork"
        if name in _EXIT:
            return "exit"
        if name in ("write", "fallocate"):
            return "write"
        return "other"

    @staticmethod
    def _open_flags(name: str, aev: AuditEvent, args: list[int | None]) -> int | None:
        if name == "creat":
            return 0o1 | O_CREAT | O_TRUNC
        if name == "open":
            return args[1]
        if name in ("openat", "open_by_handle_at"):
            return args[2]
        if name == "openat2":
            rec = aev.first("OPENAT2")
            if rec is not None and rec.fields.get("oflag"):
                try:
                    return int(rec.fields["oflag"], 8)
                except ValueError:
                    return None
        return None

    def _dirfd_is_cwd(self, name: str, args: list[int | None], second: bool) -> bool:
        idx = (_NEW_DIRFD_ARG if second else _DIRFD_ARG).get(name)
        if idx is None:
            return True  # not an *at syscall: relative names are relative to the cwd
        value = args[idx]
        return value is not None and _signed32(value) == AT_FDCWD

    def _resolve(
        self,
        item: AuditRecord | None,
        parent: AuditRecord | None,
        cwd: str | None,
        dirfd_is_cwd: bool,
    ) -> tuple[str | None, str | None, bool]:
        """(path, rel_path, path_resolved) for a PATH item."""
        if item is None:
            return None, None, False
        name = item.text("name")
        if name is None:
            return None, None, False
        if _PROC_DIRFD_NAME.match(name):
            # /proc/<pid>/fd/<n>/<name>: relative to directory descriptor <n>, spelled
            # through procfs (Bun-based harnesses write files this way). Not an absolute
            # path under the watch: resolve through the parent directory's inode.
            return name, self._rel_via_parent(name, parent), False
        if name.startswith("/"):
            path = posixpath.normpath(name)
            return path, self.rel_path(path), True
        if dirfd_is_cwd and cwd:
            path = posixpath.normpath(posixpath.join(cwd, name))
            return path, self.rel_path(path), True
        # Relative to a directory descriptor: use the parent directory's inode if known.
        return name, self._rel_via_parent(name, parent), False

    def _rel_via_parent(self, name: str, parent: AuditRecord | None) -> str | None:
        """Watch-relative path of ``name`` from its PARENT item's directory inode."""
        if parent is None:
            return None
        pino = _int(parent.fields.get("inode"))
        pdev = _audit_dev(parent.fields.get("dev"))
        prel = self._dirs.get((pdev, pino)) if pino is not None else None
        if prel is None:
            return None
        return posixpath.normpath(posixpath.join(prel, posixpath.basename(name)))

    def _fill_exec(
        self,
        ev: dict[str, Any],
        aev: AuditEvent,
        cwd: str | None,
        name: str,
        args: list[int | None],
    ) -> None:
        paths = aev.all("PATH")
        item = paths[0] if paths else None
        path, rel, resolved = self._resolve(item, None, cwd, self._dirfd_is_cwd(name, args, False))
        ev["path"], ev["rel_path"] = path, rel
        if not resolved and path is not None:
            ev["path_resolved"] = False
        if item is not None:
            ev["inode"] = _int(item.fields.get("inode"))
            ev["dev"] = _audit_dev(item.fields.get("dev"))
        ev["argv"] = aev.execve_argv()

    def _fill_file(
        self,
        ev: dict[str, Any],
        op: str,
        aev: AuditEvent,
        cwd: str | None,
        name: str,
        args: list[int | None],
    ) -> None:
        paths = aev.all("PATH")
        parents = [p for p in paths if p.fields.get("nametype") == "PARENT"]
        children = [p for p in paths if p.fields.get("nametype") != "PARENT"]
        creates = [p for p in children if p.fields.get("nametype") == "CREATE"]
        deletes = [p for p in children if p.fields.get("nametype") == "DELETE"]

        def parent_for(index: int) -> AuditRecord | None:
            if not parents:
                return None
            return parents[min(index, len(parents) - 1)]

        def put(item: AuditRecord | None, index: int, prefix: str = "") -> None:
            second = index == 1
            path, rel, resolved = self._resolve(
                item, parent_for(index), cwd, self._dirfd_is_cwd(name, args, second)
            )
            ev[f"{prefix}path"] = path
            ev[f"{prefix}rel_path"] = rel
            if not resolved and path is not None:
                ev[f"{prefix}path_resolved"] = False
            if item is not None:
                ev["inode" if not prefix else f"{prefix}inode"] = _int(item.fields.get("inode"))
                if not prefix:
                    ev["dev"] = _audit_dev(item.fields.get("dev"))
                    ev["mode"] = item.fields.get("mode")

        if op == "rename":
            new_item = creates[0] if creates else None
            new_name = new_item.text("name") if new_item is not None else None
            old_item = next((d for d in deletes if d.text("name") != new_name), None)
            if old_item is None and deletes:
                old_item = deletes[0]
            replaced = next(
                (d for d in deletes if d is not old_item and d.text("name") == new_name), None
            )
            if replaced is None and new_item is None and len(deletes) > 1:
                replaced = deletes[1]
            put(old_item, 0)
            if old_item is None and new_item is not None:
                ev["inode"] = _int(new_item.fields.get("inode"))
            put(new_item, 1, "new_")
            ev.pop("new_inode", None)  # the moved inode is `inode`; it keeps its number
            ev["replaced_inode"] = (
                _int(replaced.fields.get("inode")) if replaced is not None else None
            )
            self._track_dir_rename(ev, old_item)
            return

        if op == "link" or op == "symlink":
            new_item = creates[0] if creates else None
            old_item = next((c for c in children if c is not new_item), None)
            put(old_item, 0)
            put(new_item, 1, "new_")
            ev.pop("new_inode", None)
            return

        if op in ("create", "mkdir"):
            item = creates[0] if creates else (children[0] if children else None)
        elif op in ("unlink", "rmdir"):
            item = deletes[0] if deletes else (children[0] if children else None)
        else:
            item = children[0] if children else None
        put(item, 0)

        if name in _OPEN:
            flags = self._open_flags(name, aev, args)
            ev["open_flags"] = open_flag_names(flags) if flags is not None else None
        if name in _CHMOD:
            mode_arg = args[1] if name in ("chmod", "fchmod") else args[2]
            ev["new_mode"] = f"{mode_arg:o}" if mode_arg is not None else None
        if name in ("truncate", "truncate64", "ftruncate", "ftruncate64"):
            ev["length"] = args[1]

        if ev["success"] and ev.get("inode") is not None and ev.get("rel_path") is not None:
            key = (ev.get("dev"), ev["inode"])
            if op == "mkdir":
                self._dirs[key] = ev["rel_path"]
            elif op == "rmdir":
                self._dirs.pop(key, None)

    def _track_dir_rename(self, ev: dict[str, Any], old_item: AuditRecord | None) -> None:
        if not ev["success"] or old_item is None:
            return
        if not _is_dir_mode(old_item.fields.get("mode")):
            return
        if ev.get("inode") is not None and ev.get("new_rel_path") is not None:
            self._dirs[(ev.get("dev"), ev["inode"])] = ev["new_rel_path"]
