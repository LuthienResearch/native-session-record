"""Immutable controller-published task files, verified separately from SQLite state."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from nsr_study.experiments.contracts import Slot, Task


@runtime_checkable
class PublishesFiles(Protocol):
    def publications(self, slot: Slot, state: dict[str, Any]) -> dict[str, bytes]: ...


def expected_files(task: Task, slot: Slot, state: dict[str, Any]) -> dict[str, bytes]:
    files = task.publications(slot, state) if isinstance(task, PublishesFiles) else {}
    for name, content in files.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or not isinstance(content, bytes):
            raise ValueError("publication must be bytes at a fixed simple filename")
    return files


def verify_publications(directory: Path, files: dict[str, bytes]) -> None:
    root = directory / "publications"
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        raise ValueError("invalid publication directory")
    actual = list(root.iterdir()) if root.exists() else []
    if {p.name for p in actual} != set(files):
        raise ValueError("publication files missing or unexpected")
    for path in actual:
        if path.is_symlink() or not path.is_file() or path.read_bytes() != files[path.name]:
            raise ValueError("publication bytes differ from committed request")


def publish(directory: Path, files: dict[str, bytes]) -> None:
    """No overwrite, including same-content existing files. Failures remain unknown.

    Commit task state first, then fsync and publish files, then save observation.
    An interrupted attempt retains its state/files and is recovered as unknown;
    recovery never fabricates a successful publication or rewrites evidence.
    """
    for name, content in files.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name) or not isinstance(content, bytes):
            raise ValueError("publication must be bytes at a fixed simple filename")
    if not files:
        verify_publications(directory, files)
        return
    root = directory / "publications"
    root.mkdir(mode=0o700, exist_ok=False)
    for name, content in files.items():
        fd, name_tmp = tempfile.mkstemp(prefix=".pending-", dir=root)
        temporary = Path(name_tmp)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(temporary, root / name)
        finally:
            temporary.unlink(missing_ok=True)
    for path in (root, directory):
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    verify_publications(directory, files)
