"""Append-only, hash-chained run index (design spine §8.2).

``$NSR_DATA_DIR/runs/<phase>/<experiment>/index.jsonl`` (one per experiment; the E1 pilot's
is ``runs/pilot/e1/index.jsonl``): one line per episode manifest::

    {"seq": n, "episode_id": ..., "manifest": "<episode_id>/manifest.json",
     "manifest_sha256": ..., "prev_line_sha256": ..., "appended_ts": ...}

``prev_line_sha256`` is the SHA-256 of the previous line's bytes (without its newline),
or 64 zeros for the first line. Changing, removing, or reordering any line breaks the
chain at the next line; :func:`verify` also re-hashes every manifest it points to.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _lines(index: Path) -> list[bytes]:
    if not index.exists():
        return []
    return [ln for ln in index.read_bytes().split(b"\n") if ln.strip()]


def append(
    index: Path, episode_id: str, manifest: Path, extra: dict[str, str] | None = None
) -> dict[str, Any]:
    """Append the manifest's hash; returns the line written. ``extra`` adds fields to the
    line (e.g. the E1 runner's ``stimuli_manifest_sha256``); it cannot replace the chain
    fields. :func:`verify` checks the chain over the whole line, so extra fields are
    covered by the next line's back-link like the rest."""
    reserved = {"seq", "episode_id", "manifest", "manifest_sha256", "prev_line_sha256"}
    reserved.add("appended_ts")
    clash = sorted(reserved & (extra or {}).keys())
    if clash:
        raise ValueError(f"extra index fields may not replace {clash}")
    index.parent.mkdir(parents=True, exist_ok=True)
    with index.open("ab") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            lines = _lines(index)
            prev = hashlib.sha256(lines[-1]).hexdigest() if lines else GENESIS
            rec = {
                "seq": len(lines),
                "episode_id": episode_id,
                "manifest": manifest.relative_to(index.parent).as_posix(),
                "manifest_sha256": sha256_file(manifest),
                "prev_line_sha256": prev,
                "appended_ts": datetime.now(UTC).isoformat(timespec="microseconds"),
                **(extra or {}),
            }
            f.write(json.dumps(rec, sort_keys=True, separators=(",", ":")).encode() + b"\n")
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    return rec


@dataclass
class IndexCheck:
    ok: bool
    lines: int
    problems: list[str]
    entries: list[dict[str, Any]]


def verify(index: Path, check_manifests: bool = True) -> IndexCheck:
    problems: list[str] = []
    entries: list[dict[str, Any]] = []
    prev = GENESIS
    for i, line in enumerate(_lines(index)):
        try:
            rec = json.loads(line)
        except ValueError:
            problems.append(f"line {i}: not JSON")
            prev = hashlib.sha256(line).hexdigest()
            continue
        if rec.get("seq") != i:
            problems.append(f"line {i}: seq {rec.get('seq')}")
        if rec.get("prev_line_sha256") != prev:
            problems.append(f"line {i}: chain broken (prev_line_sha256 mismatch)")
        if check_manifests:
            m = index.parent / str(rec.get("manifest"))
            if not m.exists():
                problems.append(f"line {i}: manifest missing")
            elif sha256_file(m) != rec.get("manifest_sha256"):
                problems.append(f"line {i}: manifest hash mismatch")
        entries.append(rec)
        prev = hashlib.sha256(line).hexdigest()
    return IndexCheck(not problems, len(entries), problems, entries)
