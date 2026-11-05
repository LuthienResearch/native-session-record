"""Parse the output of ``infra/irr/sysmon/unlinked_fd.bt`` (decision 0002).

Each data line is tab-separated::

    NSRSYSMON  op  mono_ns  pid  tid  ppid  uid  inode  dev  fd  value  comm

``comm`` is last so a tab inside it cannot shift the other fields. Lines without the
``NSRSYSMON`` tag (bpftrace's own messages) are not data.
"""

from __future__ import annotations

from dataclasses import dataclass

TAG = "NSRSYSMON"
READY = "ready"
OPERATIONS = frozenset({"write", "truncate", "exit", "fork"})
# Operations with no file (inode, dev, fd are placeholders).
PROCESS_OPERATIONS = frozenset({"exit", "fork"})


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

    @property
    def dev(self) -> str:
        """Device as ``major:minor``; the kernel encodes s_dev as major << 20 | minor."""
        return f"{self.kdev >> 20}:{self.kdev & 0xFFFFF}"


def is_ready(line: str) -> bool:
    return line.rstrip("\n") == f"{TAG}\t{READY}"


def parse_line(line: str) -> BpfEvent | None:
    """Parse one data line. Returns None for anything else (including the ready line).

    Raises ValueError for a tagged line that is malformed, so a format mismatch between
    the program and this parser is loud rather than silently dropping events.
    """
    line = line.rstrip("\n")
    if not line.startswith(TAG + "\t") or is_ready(line):
        return None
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
