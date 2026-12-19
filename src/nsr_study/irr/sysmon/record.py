"""Append-only system event record: writer, tolerant reader, merged ordering.

The monitor writes one normalized event per line, in the order it captured them, and
fsyncs each line before handling the next event. Capture order is not event order: the
audit log and the bpftrace pipe deliver with different delays. Use :func:`ordered` to
merge the two sources into event order (decision 0002).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Tie-break for equal timestamps. Audit timestamps are millisecond-coarse, so an audit
# event and a bpftrace event in the same millisecond cannot be ordered from the data;
# the order below is a convention, not a measurement.
_SOURCE_RANK = {"monitor": 0, "audit": 1, "bpftrace": 2}


class RecordWriteError(Exception):
    """The system event record could not be written."""


class SysmonRecordWriter:
    """Single-writer append-only JSONL file with one fsync per line."""

    def __init__(self, path: str | Path, owner: tuple[int, int] | None = None) -> None:
        self._path = Path(path)
        try:
            self._fd: int | None = os.open(
                self._path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC, 0o600
            )
            if owner is not None:
                os.fchown(self._fd, owner[0], owner[1])
        except OSError as exc:
            self._fd = None
            raise RecordWriteError(f"cannot open system event record: {exc.strerror}") from exc

    @property
    def path(self) -> Path:
        return self._path

    def write(self, event: dict[str, Any]) -> None:
        if self._fd is None:
            raise RecordWriteError("system event record is closed")
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n"
        data = memoryview(line.encode("utf-8", errors="surrogateescape"))
        try:
            while data:
                n = os.write(self._fd, data)
                data = data[n:]
            os.fsync(self._fd)
        except OSError as exc:
            raise RecordWriteError(f"system event record write failed: {exc.strerror}") from exc

    def close(self) -> None:
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)


@dataclass(frozen=True)
class ReadResult:
    events: list[dict[str, Any]]
    truncated_final_line: bool


def read_events(path: str | Path) -> ReadResult:
    """Read a system event record.

    Every line the monitor completes ends with a newline. A final line without one was
    cut off part-way through a write: it is dropped (even if it happens to parse) and
    reported in ``truncated_final_line``. An invalid complete line raises ValueError.
    """
    lines = Path(path).read_bytes().split(b"\n")
    tail = lines.pop()  # b"" when the file ends with a newline
    events: list[dict[str, Any]] = []
    for i, raw in enumerate(lines):
        if not raw.strip():
            continue
        try:
            events.append(json.loads(raw))
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid line {i + 1} in {path}") from exc
    return ReadResult(events, bool(tail.strip()))


def order_key(event: dict[str, Any]) -> tuple[str, int, int]:
    seq = event.get("source_seq")
    return (
        str(event.get("ts") or ""),
        _SOURCE_RANK.get(str(event.get("source")), 9),
        seq if isinstance(seq, int) else 0,
    )


def ordered(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Events in event order: by timestamp, then source, then the source's own sequence
    (audit serial, bpftrace line number), which preserves each source's internal order
    among events with equal timestamps."""
    return sorted(events, key=order_key)
