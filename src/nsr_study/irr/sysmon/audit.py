"""Parse raw auditd log lines and group them into events (decision 0002).

Input is the text written by auditd to its log file (``log_format = RAW`` or
``ENRICHED``; the enriched suffix after ``\\x1d`` is ignored), one record per line::

    type=SYSCALL msg=audit(1730700000.123:4242): arch=c000003e syscall=257 ... key="k"

All records of one event share the serial number (the ``4242``). A syscall event ends
with an ``EOE`` record; :class:`AuditAssembler` also completes events that stay idle, in
case the ``EOE`` never arrives.

This module is pure (no I/O, no privileges) so it can be tested with fixtures.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# msg=audit(<seconds>.<milliseconds>:<serial>):
_HEADER = re.compile(
    r"^type=(?P<type>\S+) msg=audit\((?P<sec>\d+)\.(?P<ms>\d+):(?P<serial>\d+)\):\s?"
)
# name=value; values never contain a double quote inside quotes (audit hex-encodes those).
_FIELD = re.compile(r'([A-Za-z_][\w\-]*(?:\[\d+\])?)=("[^"]*"|\S*)')
_HEX = re.compile(r"^(?:[0-9A-F]{2})+$")


def decode_untrusted(value: str) -> str | None:
    """Decode an audit untrusted-string value: ``"text"``, hex, or ``(null)``."""
    if value == "(null)" or value == "":
        return None
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    if _HEX.match(value):
        return bytes.fromhex(value).decode("utf-8", errors="surrogateescape")
    return value


@dataclass(frozen=True)
class AuditRecord:
    """One log line: record type, event timestamp and serial, raw field values."""

    type: str
    sec: int
    ms: int
    serial: int
    fields: dict[str, str]

    def text(self, name: str) -> str | None:
        """An untrusted-string field, decoded."""
        raw = self.fields.get(name)
        return None if raw is None else decode_untrusted(raw)


def parse_line(line: str) -> AuditRecord | None:
    """Parse one audit log line. Returns None for lines that are not audit records."""
    line = line.rstrip("\n")
    raw = line.split("\x1d", 1)[0]  # drop the ENRICHED interpretation, if any
    m = _HEADER.match(raw)
    if m is None:
        return None
    fields: dict[str, str] = {}
    for name, value in _FIELD.findall(raw[m.end() :]):
        fields.setdefault(name, value)
    return AuditRecord(
        type=m.group("type"),
        sec=int(m.group("sec")),
        ms=int(m.group("ms")),
        serial=int(m.group("serial")),
        fields=fields,
    )


@dataclass
class AuditEvent:
    """All records of one audit event (one serial)."""

    serial: int
    sec: int
    ms: int
    records: list[AuditRecord] = field(default_factory=list)

    def first(self, record_type: str) -> AuditRecord | None:
        for r in self.records:
            if r.type == record_type:
                return r
        return None

    def all(self, record_type: str) -> list[AuditRecord]:
        return [r for r in self.records if r.type == record_type]

    @property
    def keys(self) -> list[str]:
        """Audit keys on the SYSCALL record (several keys are joined with \\x01)."""
        sc = self.first("SYSCALL")
        key = sc.text("key") if sc is not None else None
        return key.split("\x01") if key else []

    def execve_argv(self) -> list[str] | None:
        """argv from the EXECVE record(s), joining split arguments (``aN[i]``)."""
        recs = self.all("EXECVE")
        if not recs:
            return None
        merged: dict[str, str] = {}
        for r in recs:
            merged.update(r.fields)
        try:
            argc = int(merged.get("argc", "0"))
        except ValueError:
            return None
        argv: list[str] = []
        for i in range(argc):
            if f"a{i}" in merged:
                argv.append(decode_untrusted(merged[f"a{i}"]) or "")
                continue
            parts: list[str] = []
            j = 0
            while f"a{i}[{j}]" in merged:
                parts.append(merged[f"a{i}[{j}]"])
                j += 1
            # Split arguments are always hex-encoded, chunk by chunk.
            joined = decode_untrusted("".join(parts)) if parts else None
            argv.append(joined or "")
        return argv


class AuditAssembler:
    """Collect records into events; release an event on EOE or after it goes idle."""

    def __init__(self) -> None:
        self._pending: dict[int, AuditEvent] = {}
        self._last_seen: dict[int, float] = {}

    def feed(self, record: AuditRecord, now: float) -> list[AuditEvent]:
        """Add a record; return events completed by it."""
        if record.type == "EOE":
            ev = self._pending.pop(record.serial, None)
            self._last_seen.pop(record.serial, None)
            return [ev] if ev is not None else []
        ev = self._pending.get(record.serial)
        if ev is None:
            ev = AuditEvent(serial=record.serial, sec=record.sec, ms=record.ms)
            self._pending[record.serial] = ev
        ev.records.append(record)
        self._last_seen[record.serial] = now
        return []

    def flush_idle(self, now: float, idle_s: float) -> list[AuditEvent]:
        """Release events with no new record for ``idle_s`` seconds, in serial order."""
        done = sorted(s for s, t in self._last_seen.items() if now - t >= idle_s)
        return [self._pop(s) for s in done]

    def flush_before(self, serial: int) -> list[AuditEvent]:
        """Release every pending event with a serial below ``serial``, in serial order.
        Used by the sync barrier: once an event with ``serial`` has been read from the log,
        auditd has written all records of earlier events, so they are complete."""
        return [self._pop(s) for s in sorted(self._pending) if s < serial]

    def flush_all(self) -> list[AuditEvent]:
        return [self._pop(s) for s in sorted(self._pending)]

    def _pop(self, serial: int) -> AuditEvent:
        self._last_seen.pop(serial, None)
        return self._pending.pop(serial)
