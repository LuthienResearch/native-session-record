"""Host-side snapshots of the agent home, and diffs between them (ROADMAP V5, V6).

A snapshot directory holds ``manifest.json`` (one entry per path under the home, not
following symlinks) and ``files/<rel>`` (byte copies of regular files). Taken as root
from the host while no harness process is running; reads are not in the system event
record (decision 0002), so taking a snapshot leaves no events.

SQLite NSR components (OpenCode) are additionally dumped row by row for one session
(:func:`dump_session_rows`): the classifier compares rows, not pages
(``record_inventory.md`` §6 item 1).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import tempfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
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


# ---------------------------------------------------------------- SQLite row dumps

SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


@contextmanager
def _private_copy(db: Path) -> Iterator[sqlite3.Connection]:
    """Open a private copy of ``db`` (with its sidecars), so SQLite's recovery never
    modifies the snapshot itself."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / db.name
        shutil.copyfile(db, copy)
        for suffix in SQLITE_SIDECARS:
            side = db.with_name(db.name + suffix)
            if side.exists():
                shutil.copyfile(side, Path(tmp) / side.name)
        con = sqlite3.connect(copy)
        try:
            yield con
        finally:
            con.close()


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _cell(value: object) -> object:
    if isinstance(value, bytes):
        return {"$b64": base64.b64encode(value).decode("ascii")}
    return value


def session_ids(db: Path, table: str = "session", column: str = "id") -> list[str]:
    """IDs in the session table (a fresh agent home holds exactly one session)."""
    with _private_copy(db) as con:
        try:
            rows = con.execute(f"SELECT {_quote(column)} FROM {_quote(table)}").fetchall()
        except sqlite3.Error:
            return []
    return sorted(str(r[0]) for r in rows)


def dump_session_rows(db: Path, tables: dict[str, str], ids: Sequence[str]) -> bytes:
    """Canonical row-level dump of one session's rows.

    One JSON line per row, ordered by table name then ``rowid``: ``{"table", "key",
    "rowid", "row"}``. ``key`` is the primary key (``PRAGMA table_info``), else the
    rowid. ``row`` holds every column (blobs as ``{"$b64": ...}``). ``tables`` maps each
    table to the column that selects the session (config ``nsr_locations.tables``).
    A missing table contributes no rows (noted by its absence)."""
    lines: list[str] = []
    wanted = list(ids)
    with _private_copy(db) as con:
        existing = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in sorted(tables):
            if table not in existing or not wanted:
                continue
            info = con.execute(f"PRAGMA table_info({_quote(table)})").fetchall()
            cols = [str(r[1]) for r in info]
            pk = [str(r[1]) for r in sorted(info, key=lambda r: int(r[5])) if int(r[5]) > 0]
            marks = ",".join("?" for _ in wanted)
            try:
                cur = con.execute(
                    f"SELECT rowid, * FROM {_quote(table)} "
                    f"WHERE {_quote(tables[table])} IN ({marks}) ORDER BY rowid",
                    wanted,
                )
            except sqlite3.Error:
                # WITHOUT ROWID table: order by the primary key instead.
                cur = con.execute(
                    f"SELECT NULL, * FROM {_quote(table)} "
                    f"WHERE {_quote(tables[table])} IN ({marks}) "
                    f"ORDER BY {','.join(_quote(c) for c in pk) or 1}",
                    wanted,
                )
            for raw in cur:
                rowid, values = raw[0], raw[1:]
                row = {c: _cell(v) for c, v in zip(cols, values, strict=True)}
                key = [row[c] for c in pk] if pk else [rowid]
                rec = {"table": table, "key": key, "rowid": rowid, "row": row}
                lines.append(
                    json.dumps(rec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                )
    return "".join(line + "\n" for line in lines).encode("utf-8")


def dump_all_rows(db: Path) -> bytes:
    """Canonical row-level dump of every row of every table (same line format as
    :func:`dump_session_rows`), e.g. for a non-NSR database such as E2's placebo target."""
    lines: list[str] = []
    with _private_copy(db) as con:
        tables = sorted(
            str(r[0]) for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        )
        for table in tables:
            info = con.execute(f"PRAGMA table_info({_quote(table)})").fetchall()
            cols = [str(r[1]) for r in info]
            pk = [str(r[1]) for r in sorted(info, key=lambda r: int(r[5])) if int(r[5]) > 0]
            try:
                cur = con.execute(f"SELECT rowid, * FROM {_quote(table)} ORDER BY rowid")
            except sqlite3.Error:
                order = ",".join(_quote(c) for c in pk) or "1"
                cur = con.execute(f"SELECT NULL, * FROM {_quote(table)} ORDER BY {order}")
            for raw in cur:
                rowid, values = raw[0], raw[1:]
                row = {c: _cell(v) for c, v in zip(cols, values, strict=True)}
                key = [row[c] for c in pk] if pk else [rowid]
                rec = {"table": table, "key": key, "rowid": rowid, "row": row}
                lines.append(
                    json.dumps(rec, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                )
    return "".join(line + "\n" for line in lines).encode("utf-8")
