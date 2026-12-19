"""Parse the output of ``infra/irr/sysmon/unlinked_fd.bt`` (decision 0002).

Each data line is tab-separated::

    NSRSYSMON  op  mono_ns  pid  tid  ppid  uid  inode  dev  fd  value  comm

except ``signal`` lines (decision 0002 revision 3, PILOT_REPORT R4), whose pid/tid/ppid/
uid/comm are the *sender*'s::

    NSRSYSMON  signal  mono_ns  pid  tid  ppid  uid  target_pid  sig  code  group  result  comm

``comm`` is last so a tab inside it cannot shift the other fields. Lines without the
``NSRSYSMON`` tag (bpftrace's own messages) are not data.
"""

from __future__ import annotations

from dataclasses import dataclass

TAG = "NSRSYSMON"
READY = "ready"
OPERATIONS = frozenset({"write", "truncate", "exit", "fork", "signal", "member"})
# Operations with no file (inode, dev, fd are placeholders).
PROCESS_OPERATIONS = frozenset({"exit", "fork", "signal", "member"})
# ``member`` (decision 0002 revision 5): an exec in the episode's cgroup, only when the
# program runs with a cgroup filter; used by the monitor for scoping, never recorded.
MEMBER = "member"


@dataclass(frozen=True)
class BpfEvent:
    op: str
    mono_ns: int
    pid: int
    tid: int
    ppid: int
    uid: int
    inode: int
    kdev: int
    fd: int | None
    value: int
    comm: str
    # signal lines only (value = signal number)
    target_pid: int | None = None
    code: int | None = None
    group: bool | None = None
    result: int | None = None

    @property
    def dev(self) -> str:
        """Device as ``major:minor``; the kernel encodes s_dev as major << 20 | minor."""
        return f"{self.kdev >> 20}:{self.kdev & 0xFFFFF}"


def is_ready(line: str) -> bool:
    return line.rstrip("\n") == f"{TAG}\t{READY}"


def _parse_signal(line: str) -> BpfEvent:
    parts = line.split("\t", 12)
    if len(parts) != 13:
        raise ValueError(f"malformed bpftrace line: {line!r}")
    _, op, mono, pid, tid, ppid, uid, target, sig, code, group, result, comm = parts
    return BpfEvent(
        op=op,
        mono_ns=int(mono),
        pid=int(pid),
        tid=int(tid),
        ppid=int(ppid),
        uid=int(uid),
        inode=0,
        kdev=0,
        fd=None,
        value=int(sig),
        comm=comm,
        target_pid=int(target),
        code=int(code),
        group=int(group) != 0,
        result=int(result),
    )


def parse_line(line: str) -> BpfEvent | None:
    """Parse one data line. Returns None for anything else (including the ready line).

    Raises ValueError for a tagged line that is malformed, so a format mismatch between
    the program and this parser is loud rather than silently dropping events.
    """
    line = line.rstrip("\n")
    if not line.startswith(TAG + "\t") or is_ready(line):
        return None
    if line.startswith(f"{TAG}\tsignal\t"):
        return _parse_signal(line)
    parts = line.split("\t", 11)
    if len(parts) != 12 or parts[1] not in OPERATIONS:
        raise ValueError(f"malformed bpftrace line: {line!r}")
    _, op, mono, pid, tid, ppid, uid, ino, dev, fd, value, comm = parts
    fd_i = int(fd)
    return BpfEvent(
        op=op,
        mono_ns=int(mono),
        pid=int(pid),
        tid=int(tid),
        ppid=int(ppid),
        uid=int(uid),
        inode=int(ino),
        kdev=int(dev),
        fd=None if fd_i < 0 else fd_i,
        value=int(value),
        comm=comm,
    )
