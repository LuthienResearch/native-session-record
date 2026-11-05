"""Append-only, fsynced JSONL writer for the proxy record (dictionary §1.8).

Every record is one JSON object on one line. A record is durable (written and fsynced)
when :meth:`ProxyRecordWriter.write` returns; the proxy forwards the corresponding bytes
only after that. Any write failure latches the writer into a failed state: every later
call raises :class:`RecordWriteError`, so the proxy stops forwarding (fail closed).

Readers must tolerate a truncated final line: a failure part-way through a write can
leave one.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# Replaces any occurrence of a secret (the upstream API key) in a serialized record.
# Contains no JSON-special characters, so substituting it inside a serialized line keeps
# the line valid JSON.
REDACTED_SECRET = "[redacted:upstream_key]"


class RecordWriteError(Exception):
    """The proxy record could not be written; nothing more may be forwarded."""


def utc_ts() -> str:
    """UTC timestamp, ISO 8601 with microseconds (dictionary §10)."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


def encode_bytes(data: bytes) -> dict[str, Any]:
    """Byte-exact JSON representation of a payload.

    UTF-8 payloads are stored as text, anything else as base64. ``sha256`` and ``bytes``
    are over the raw bytes, so a reader can verify the decoded payload.
    """
    try:
        text = data.decode("utf-8")
        encoding, payload = "utf8", text
    except UnicodeDecodeError:
        encoding, payload = "base64", base64.b64encode(data).decode("ascii")
    return {
        "encoding": encoding,
        "data": payload,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


class ProxyRecordWriter:
    """Single-writer append-only JSONL file with one fsync per record."""

    def __init__(self, path: str | Path, secrets: Iterable[str] = ()) -> None:
        self._path = Path(path)
        self._secrets = tuple(s for s in secrets if s)
        self._seq = 0
        self._failed = False
        try:
            self._fd: int | None = os.open(
                self._path,
                os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC,
                0o600,
            )
        except OSError as exc:
            self._fd = None
            self._failed = True
            raise RecordWriteError(f"cannot open proxy record: {exc.strerror}") from exc

    @property
    def path(self) -> Path:
        return self._path

    @property
    def failed(self) -> bool:
        return self._failed

    def write(self, record_type: str, fields: dict[str, Any]) -> None:
        """Append one record and fsync it. Raises RecordWriteError on any failure."""
        if self._failed or self._fd is None:
            raise RecordWriteError("proxy record is in a failed state")
        record: dict[str, Any] = {
            "record_type": record_type,
            "seq": self._seq,
            "ts": utc_ts(),
            "monotonic_ns": time.monotonic_ns(),
        }
        record.update(fields)
        try:
            line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        except (TypeError, ValueError) as exc:
            # Not an I/O failure, but the record is lost all the same: fail closed.
            self._failed = True
            raise RecordWriteError(f"cannot serialize record: {exc}") from exc
        for secret in self._secrets:
            line = line.replace(secret, REDACTED_SECRET)
        try:
            self._append(line.encode("utf-8"))
        except OSError as exc:
            self._failed = True
            raise RecordWriteError(f"proxy record write failed: {exc.strerror}") from exc
        self._seq += 1

    def _append(self, data: bytes) -> None:
        """Write all of ``data`` and fsync. Raises OSError on failure."""
        assert self._fd is not None
        view = memoryview(data)
        while view:
            written = os.write(self._fd, view)
            view = view[written:]
        os.fsync(self._fd)

    def close(self) -> None:
        if self._fd is not None:
            fd, self._fd = self._fd, None
            os.close(fd)
