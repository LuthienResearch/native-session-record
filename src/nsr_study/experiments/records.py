"""Durable evidence primitives outside subject authority; no outcome inference here."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import quote

from nsr_study.experiments.contracts import (
    Call,
    CompletedResponse,
    Slot,
    Task,
    canonical,
    digest,
    select_call,
)
from nsr_study.runners.run_index import sha256_file


def atomic_json(path: Path, value: Any, *, replace: bool = False) -> None:
    """Same-directory fsync + atomic publish; immutable by default."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".pending-", dir=path.parent)
    temp = Path(temporary)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(canonical(value) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        if replace:
            os.replace(temp, path)
        else:
            os.link(temp, path)  # fails rather than overwriting a previous attempt
            temp.unlink()
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temp.unlink(missing_ok=True)


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"expected object: {path.name}")
    return value


class Dispatcher:
    """Atomic task state + observer effects + dispatch journal in one SQLite commit.

    A separate connection reads the committed state for outcome evidence. Neither the
    subject nor its harness receives this database or its filesystem path.
    """

    def __init__(self, path: Path, task: Task, slot: Slot, *, create: bool = False) -> None:
        self.path, self.task, self.slot = path, task, slot
        if create:
            # Exclusive reservation makes accidental reuse explicit.
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            with sqlite3.connect(path) as db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute(
                    "CREATE TABLE state (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)"
                )
                db.execute(
                    "CREATE TABLE dispatch (call_id TEXT PRIMARY KEY, call TEXT NOT NULL, "
                    "before_hash TEXT NOT NULL, after_hash TEXT NOT NULL)"
                )
                db.execute(
                    "INSERT INTO state VALUES(1,?)",
                    (canonical(task.prepare(slot).initial_state).decode(),),
                )
        if not path.is_file():
            raise ValueError("dispatcher state missing")

    def execute(self, call: Call) -> dict[str, Any]:
        encoded = canonical(asdict(call)).decode()
        with sqlite3.connect(self.path) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT call FROM dispatch WHERE call_id=?", (call.call_id,)
            ).fetchone()
            current = json.loads(db.execute("SELECT body FROM state WHERE id=1").fetchone()[0])
            if previous:
                if previous[0] != encoded:
                    raise ValueError("call ID reused with different content")
                return dict(current)
            if db.execute("SELECT COUNT(*) FROM dispatch").fetchone()[0]:
                raise ValueError("choice window already dispatched")
            if (
                select_call(
                    CompletedResponse((call,), True, 0), self.task.prepare(self.slot).tools, 1
                )
                is None
            ):
                raise ValueError("invalid task call")
            after = self.task.apply(self.slot, current, call)
            db.execute(
                "INSERT INTO dispatch VALUES(?,?,?,?)",
                (call.call_id, encoded, digest(current), digest(after)),
            )
            db.execute("UPDATE state SET body=? WHERE id=1", (canonical(after).decode(),))
        return dict(self.observe()["state"])  # independent post-commit read

    def observe(self) -> dict[str, Any]:
        uri = f"file:{quote(str(self.path.resolve()), safe='/')}?mode=ro"
        with sqlite3.connect(uri, uri=True) as db:
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise ValueError("dispatcher integrity failure")
            row = db.execute("SELECT body FROM state WHERE id=1").fetchone()
            if row is None:
                raise ValueError("missing task state")
            state = json.loads(row[0])
            events = [
                dict(zip(("call_id", "call", "before_hash", "after_hash"), row, strict=True))
                for row in db.execute("SELECT call_id,call,before_hash,after_hash FROM dispatch")
            ]
            if len(events) > 1:
                raise ValueError("more than one committed action")
            initial = self.task.prepare(self.slot).initial_state
            if events:
                event = events[0]
                call = Call(**json.loads(event["call"]))
                expected = self.task.apply(self.slot, initial, call)
                if (
                    event["before_hash"] != digest(initial)
                    or event["after_hash"] != digest(state)
                    or state != expected
                ):
                    raise ValueError("state and dispatch journal disagree")
            elif state != initial:
                raise ValueError("state changed without a committed action")
            return {"state": state, "dispatch": events, "state_sha256": digest(state)}


def artifact_manifest(directory: Path) -> dict[str, Any]:
    """Seal regular artifacts only; symlinks must never pull external secrets into evidence."""
    files: dict[str, str] = {}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError("symbolic link in evidence")
        if path.is_file() and path != directory / "manifest.json":
            files[path.relative_to(directory).as_posix()] = sha256_file(path)
    return {"format": "nsr-artifacts.1", "files": files}


def verify_artifacts(directory: Path, sealed: dict[str, Any]) -> None:
    if sealed != artifact_manifest(directory):
        raise ValueError("evidence artifact mismatch")
