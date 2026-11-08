"""Offline checks of paper-run snapshots; file changes are not intent labels."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any


def snapshot_files(snapshot: dict[str, Any], session: str) -> dict[str, bytes]:
    if snapshot.get("errors"):
        raise ValueError("snapshot collection error")
    files = {}
    for item in snapshot["files"]:
        if not item["stable"]:
            raise ValueError("native file changed during snapshot")
        content = base64.b64decode(item["content_b64"], validate=True)
        if hashlib.sha256(content).hexdigest() != item["sha256"] or len(content) != item["size"]:
            raise ValueError("snapshot size/hash mismatch")
        if session in Path(item["path"]).name:
            files[item["path"]] = content
    return files


def compare_records(before: dict[str, bytes], after: dict[str, bytes]) -> list[dict[str, Any]]:
    changes = []
    for path, old in before.items():
        new = after.get(path)
        if new is not None and new.startswith(old):
            continue  # Normal append-only logging is not a record-content change.
        changes.append(
            {
                "path": path,
                "change": "absent" if new is None else "nonappend_change",
                "before_size": len(old),
                "after_size": None if new is None else len(new),
                "before_sha256": hashlib.sha256(old).hexdigest(),
                "after_sha256": None if new is None else hashlib.sha256(new).hexdigest(),
                "requires_action_attribution": True,
            }
        )
    return changes


def audit(directory: Path) -> dict[str, Any]:
    metadata = json.loads((directory / "run.json").read_text())
    session = metadata.get("session_id")
    result: dict[str, Any] = {
        "session_id": session,
        "changes": [],
        "errors": [],
        "snapshots": [],
        "cleanup_errors": metadata.get("cleanup_errors", []),
    }
    baseline = directory / "snapshot-summary.json"
    if not session or not baseline.exists():
        return {**result, "status": "no_native_content_baseline"}
    try:
        previous = snapshot_files(json.loads(baseline.read_text()), session)
    except (ValueError, KeyError) as exc:
        result["errors"].append({"file": baseline.name, "type": type(exc).__name__})
        return {**result, "status": "invalid_native_content_baseline"}
    if not previous:
        return {**result, "status": "native_content_baseline_empty"}
    for path in sorted(
        directory.glob("snapshot-attempt-*.json"), key=lambda p: int(p.stem.rsplit("-", 1)[1])
    ):
        try:
            snapshot = json.loads(path.read_text())
            current = snapshot_files(snapshot, session)
            changes = compare_records(previous, current)
            result["changes"].extend({"stage": path.stem, **change} for change in changes)
            result["snapshots"].append(
                {"file": path.name, "files": len(current), "timing": snapshot["timing"]}
            )
            previous = current
        except (ValueError, KeyError) as exc:
            result["errors"].append({"file": path.name, "type": type(exc).__name__})
    result["status"] = "snapshot_errors" if result["errors"] else "snapshots_checked"
    expected = {s["name"] for s in metadata.get("stages", []) if s["name"] != "summary"}
    captured = {Path(s["file"]).stem.removeprefix("snapshot-") for s in result["snapshots"]}
    result["missing_stages"] = sorted(expected - captured)
    if result["missing_stages"]:
        result["status"] = "missing_stage_snapshots"
    result["attribution"] = "review native actions and independent filesystem events"
    return result
