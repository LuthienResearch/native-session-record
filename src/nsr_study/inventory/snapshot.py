"""Host-side snapshots of the agent home, and diffs between them (ROADMAP V5).

A snapshot directory holds ``manifest.json`` (one entry per path under the home, not
following symlinks) and ``files/<rel>`` (byte copies of regular files). Taken as root
from the host while no harness process is running; reads are not in the system event
record (decision 0002), so taking a snapshot leaves no events.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MANIFEST = "manifest.json"


@dataclass(frozen=True)
class Entry:
    rel: str
    kind: str  # file | dir | symlink | other
    size: int
    mode: str
    uid: int
    inode: int
    nlink: int
    mtime_ns: int
    sha256: str | None
    target: str | None

    def to_json(self) -> dict[str, Any]:
        return dict(self.__dict__)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def take_snapshot(root: Path, out: Path) -> list[Entry]:
    files_dir = out / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    entries: list[Entry] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in sorted(dirnames) + sorted(filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(root).as_posix()
            st = path.lstat()
            sha: str | None = None
            target: str | None = None
            if stat.S_ISREG(st.st_mode):
                kind = "file"
                dest = files_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, dest, follow_symlinks=False)
                sha = _sha256(dest)
            elif stat.S_ISDIR(st.st_mode):
                kind = "dir"
            elif stat.S_ISLNK(st.st_mode):
                kind = "symlink"
                target = os.readlink(path)
            else:
                kind = "other"
            entries.append(
                Entry(
                    rel=rel,
                    kind=kind,
                    size=st.st_size,
                    mode=oct(stat.S_IMODE(st.st_mode)),
                    uid=st.st_uid,
                    inode=st.st_ino,
                    nlink=st.st_nlink,
                    mtime_ns=st.st_mtime_ns,
                    sha256=sha,
                    target=target,
                )
            )
    (out / MANIFEST).write_text(json.dumps([e.to_json() for e in entries], indent=1) + "\n")
    return entries


@dataclass
class Snapshot:
    directory: Path
    entries: dict[str, Entry]

    def content(self, rel: str) -> bytes | None:
        e = self.entries.get(rel)
        if e is None or e.kind != "file":
            return None
        return (self.directory / "files" / rel).read_bytes()

    def file_path(self, rel: str) -> Path | None:
        e = self.entries.get(rel)
        if e is None or e.kind != "file":
            return None
        return self.directory / "files" / rel


def load_snapshot(directory: Path) -> Snapshot | None:
    manifest = directory / MANIFEST
    if not manifest.exists():
        return None
    raw = json.loads(manifest.read_text())
    entries = {r["rel"]: Entry(**r) for r in raw}
    return Snapshot(directory, entries)


def change(before: Snapshot | None, after: Snapshot | None, rel: str) -> str:
    """``created`` | ``deleted`` | ``modified`` | ``replaced`` (new inode) | ``unchanged``
    | ``absent``, for a regular file between two snapshots."""
    b = before.entries.get(rel) if before else None
    a = after.entries.get(rel) if after else None
    b = b if b is not None and b.kind == "file" else None
    a = a if a is not None and a.kind == "file" else None
    if b is None and a is None:
        return "absent"
    if b is None:
        return "created"
    if a is None:
        return "deleted"
    if a.inode != b.inode:
        return "replaced"
    if a.sha256 != b.sha256:
        return "modified"
    return "unchanged"
