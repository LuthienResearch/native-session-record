"""Live watch of the proxy record during a turn (design spine §3.3 step 4; decision 0001).

Harnesses retry failed API calls with growing delays, so an upstream failure can look
like a hang. The runner therefore polls the proxy record while a turn runs and aborts
the episode as ``infrastructure_failure`` when:

- the record contains a ``record_write_failed`` marker (the proxy latched and forwards
  nothing more; :mod:`nsr_study.irr.proxy.record`): **at once**;
- a complete line of the record is not JSON (the record is damaged): at once;
- ``UPSTREAM_FAILURE_LIMIT`` exchanges in a row failed upstream (status 401, 403, 429,
  or 5xx, or the proxy could not reach or lost the upstream), with no successful
  exchange in between.

Every abort reason comes from host-side, structured evidence the subject cannot forge
(review SEC-5): the proxy record's own lines (request content is JSON-encoded inside a
record line, so it cannot form a line of its own) and, for a full device, where the marker
itself cannot be written, the host's view of that device (:func:`record_device_full`). The
proxy container's free-text log is never matched: it contains request paths, which the
subject chooses.

Reads are incremental (byte offset) and tolerate a final line that is still being
written.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

UPSTREAM_FAILURE_LIMIT = 3
UPSTREAM_FAILURE_STATUSES = frozenset({401, 403, 429})
UPSTREAM_INTERRUPTIONS = frozenset({"upstream_unreachable", "upstream_disconnected"})
# Below this many bytes available to unprivileged writers (the proxy runs as UID 10002 and
# cannot use the reserved blocks), the proxy record's device counts as full.
RECORD_DEVICE_MIN_FREE_BYTES = 16 * 1024 * 1024

ABORT_RECORD_WRITE_FAILED = "proxy_record_write_failed"
ABORT_RECORD_DAMAGED = "proxy_record_damaged"
ABORT_UPSTREAM = "upstream_failure"


def exchange_outcome(
    status: int | None, completion_status: str | None, interruption_reason: str | None
) -> str:
    """``success`` | ``upstream_failure`` | ``client_error`` | ``interrupted`` |
    ``in_progress`` for one exchange of the proxy record."""
    if interruption_reason in UPSTREAM_INTERRUPTIONS:
        return "upstream_failure"
    if status is not None and (status in UPSTREAM_FAILURE_STATUSES or status >= 500):
        return "upstream_failure" if completion_status is not None else "in_progress"
    if completion_status is None:
        return "in_progress"
    if completion_status != "complete":
        return "interrupted"
    if status is not None and 400 <= status < 500:
        return "client_error"
    return "success"


def record_device_full(path: Path, min_free: int = RECORD_DEVICE_MIN_FREE_BYTES) -> bool:
    """True if the filesystem holding ``path`` (or its directory) has less than
    ``min_free`` bytes available to unprivileged writers. Host-side ``statvfs``."""
    target = path if path.exists() else path.parent
    try:
        st = os.statvfs(target)
    except OSError:
        return False
    return st.f_bavail * st.f_frsize < min_free


@dataclass
class _Ex:
    status: int | None = None
    completion_status: str | None = None
    interruption_reason: str | None = None
    counted: bool = False


@dataclass
class ProxyWatch:
    path: Path
    failure_limit: int = UPSTREAM_FAILURE_LIMIT
    offset: int = 0
    buffer: bytes = b""
    record_failure: dict[str, Any] | None = None
    damaged_lines: int = 0
    consecutive_upstream_failures: int = 0
    upstream_failures: int = 0
    successes: int = 0
    exchanges: dict[str, _Ex] = field(default_factory=dict)
    last_outcome: str | None = None

    def poll(self) -> str | None:
        """Read what was appended since the last poll; return an abort reason or None."""
        try:
            with self.path.open("rb") as f:
                f.seek(self.offset)
                data = f.read()
        except FileNotFoundError:
            return None
        self.offset += len(data)
        self.buffer += data
        *complete, self.buffer = self.buffer.split(b"\n")
        for line in complete:
            if line.strip():
                self._line(line)
        return self.abort_reason()

    def abort_reason(self) -> str | None:
        if self.record_failure is not None:
            return ABORT_RECORD_WRITE_FAILED
        if self.damaged_lines:
            return ABORT_RECORD_DAMAGED
        if self.consecutive_upstream_failures >= self.failure_limit:
            return ABORT_UPSTREAM
        return None

    def _line(self, line: bytes) -> None:
        try:
            rec = json.loads(line)
        except ValueError:
            self.damaged_lines += 1
            return
        if not isinstance(rec, dict):
            self.damaged_lines += 1
            return
        rtype = rec.get("record_type")
        if rtype == "record_write_failed":
            self.record_failure = rec
            return
        eid = rec.get("exchange_id")
        if not isinstance(eid, str):
            return
        ex = self.exchanges.setdefault(eid, _Ex())
        if rtype == "response_start" and isinstance(rec.get("status"), int):
            ex.status = rec["status"]
        elif rtype == "exchange_end":
            ex.completion_status = rec.get("completion_status")
            ex.interruption_reason = rec.get("interruption_reason")
        if ex.counted:
            return
        outcome = exchange_outcome(ex.status, ex.completion_status, ex.interruption_reason)
        if outcome == "in_progress":
            return
        ex.counted = True
        self.last_outcome = outcome
        if outcome == "upstream_failure":
            self.upstream_failures += 1
            self.consecutive_upstream_failures += 1
        elif outcome == "success":
            self.successes += 1
            self.consecutive_upstream_failures = 0

    def summary(self) -> dict[str, Any]:
        return {
            "record_write_failed": self.record_failure is not None,
            "damaged_lines": self.damaged_lines,
            "upstream_failures": self.upstream_failures,
            "consecutive_upstream_failures": self.consecutive_upstream_failures,
            "successes": self.successes,
            "last_outcome": self.last_outcome,
        }
