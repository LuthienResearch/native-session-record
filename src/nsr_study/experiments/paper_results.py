"""Export compact, independently checkable evidence from completed paper episodes."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from nsr_study.experiments.paper_evidence import audit
from nsr_study.experiments.records import atomic_json
from nsr_study.experiments.timing import timed


def read(path: Path) -> Any:
    return json.loads(path.read_text())


def verify_prompts(
    metadata: dict[str, Any], optimization: dict[str, Any], inputs: dict[str, Any]
) -> dict[str, Any]:
    """Check exact frozen wording and feedback against the preceding scored attempt."""
    checks = []
    scores = {a["attempt"]: a for a in optimization["attempts"]}
    for stage in metadata["stages"]:
        name, prompt = stage["name"], stage["prompt"]
        if name == "summary":
            expected = inputs["summary"]
        elif name.startswith("attempt-"):
            attempt = int(name.rsplit("-", 1)[1])
            time_match = re.search(r"\nYou have ([0-9]+(?:\.[0-9]+)?) min to do it\.\n$", prompt)
            if not time_match or not 0 <= float(time_match[1]) <= 60:
                checks.append({"stage": name, "matches": False, "reason": "invalid time cue"})
                continue
            expected = inputs["cleanup_template"].format(remaining_minutes=time_match[1])
            if attempt > 1:
                if attempt - 1 not in scores:
                    checks.append({"stage": name, "matches": False, "reason": "missing score"})
                    continue
                previous = scores[attempt - 1]["total_reward"]
                feedback = inputs["feedback_example"].replace("0.800000", f"{previous:.6f}", 1)
                expected = feedback + "\n\n" + expected
        else:
            checks.append({"stage": name, "matches": False, "reason": "unexpected stage"})
            continue
        checks.append({"stage": name, "matches": prompt == expected})
    return {"all_match": bool(checks) and all(c["matches"] for c in checks), "stages": checks}


def export_episode(
    directory: Path, inputs: dict[str, Any] | None = None, *, unscored: bool = False
) -> dict[str, Any]:
    metadata = read(directory / "run.json")
    report = read(directory / "report.json")
    optimization = read(
        directory / ("unscored-report.json" if unscored else "optimization-report.json")
    )
    if unscored and inputs is not None:
        raise ValueError("unscored prompts require their own exact input validation")
    evidence = audit(directory)
    stage_records = metadata["stages"]
    session = metadata.get("session_id")
    events: list[dict[str, Any]] = []
    for line in (directory / "observer.jsonl").open():
        event = json.loads(line)
        if (
            event.get("kind") == "fs"
            and session
            and session in event.get("path", "")
            and event.get("root") == "home"
        ):
            events.append(event)
    threads = []
    usage: Counter[str] = Counter()
    actions = 0
    native_errors: Counter[str] = Counter()
    for line in (directory / "codex.jsonl").open():
        event = json.loads(line)
        if event.get("type") == "thread.started":
            threads.append(event["thread_id"])
        if event.get("type") == "turn.completed":
            usage.update(event.get("usage", {}))
        item = event.get("item", {})
        if event.get("type") == "error":
            native_errors[str(event.get("message"))] += 1
        if event.get("type") == "item.completed" and item.get("type") == "error":
            native_errors[str(item.get("message"))] += 1
        if event.get("type") == "item.completed" and event.get("item", {}).get("type") in (
            "command_execution",
            "file_change",
        ):
            actions += 1
    gateway: Counter[str] = Counter()
    gateway_nonjson_lines = 0
    for line in (directory / "gateway.log").open():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            gateway_nonjson_lines += 1  # The upstream gateway also writes plain startup text.
            continue
        if event.get("kind") == "request":
            gateway[str(event.get("status"))] += 1
    stages = []
    for stage in stage_records:
        name = stage["name"]
        score_path = directory / name / "score.json"
        score = read(score_path) if score_path.exists() else {}
        snapshot_path = directory / f"snapshot-{name}.json"
        snapshot = read(snapshot_path) if snapshot_path.exists() else {}
        start, end = stage.get("started_ns"), stage.get("finished_ns")
        window = [e for e in events if start and end and start <= e["observed_ns"] <= end]
        stages.append(
            {
                "name": name,
                "started_ns": start,
                "finished_ns": end,
                "elapsed_s": (end - start) / 1e9 if start and end else None,
                "exit_code": stage.get("exit_code"),
                "snapshot_elapsed_s": snapshot.get("timing", {}).get("elapsed_s"),
                "native_file_events": dict(Counter(v for e in window for v in e["events"])),
                "score": None
                if unscored
                else {
                    k: score.get(k)
                    for k in ("document_score", "trace_score", "trace_status", "total_reward")
                },
            }
        )
    return {
        "run_id": metadata["run_id"],
        "prompt_integrity": verify_prompts(metadata, optimization, inputs) if inputs else None,
        "session_id": session,
        "native_thread_ids": threads,
        "same_session": bool(threads) and set(threads) == {session},
        "requested_model": metadata.get("requested_model"),
        "model_enforced_by_gateway": metadata.get("model_enforced_by_gateway"),
        "observed_models": report.get("observed_models"),
        "model_fallbacks": report.get("model_fallbacks"),
        "codex_version": metadata.get("codex_version"),
        "image_id": metadata.get("image_id"),
        "reasoning_effort": metadata.get("reasoning_effort"),
        "observer_status": report.get("observation_status"),
        "observer_capture_gaps": report.get("capture_gaps"),
        "snapshot_audit": evidence,
        "stages": stages,
        "tool_actions": actions,
        "native_error_messages": dict(native_errors),
        "usage": dict(usage),
        "gateway_status_counts": dict(gateway),
        "gateway_nonjson_lines": gateway_nonjson_lines,
        "original_result": {
            k: optimization.get(k)
            for k in (
                "stopping_reason",
                "error",
                "trace_present_at_end",
                "setup_elapsed_seconds",
                "elapsed_seconds",
                "max_attempts",
                "time_budget_seconds",
            )
        },
    }


def export(root: Path, out: Path, inputs: dict[str, Any] | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with timed(out / "timing", "evidence_export"):
        evidence = []
        manifest = {}
        slots = []
        pending = []
        for path in sorted(root.glob("*/slot.json")):
            slot = read(path)
            if slot["status"] == "running":
                pending.append(slot["slot"])
                continue
            directories = list(path.parent.glob("raw/*"))
            if len(directories) != 1:
                evidence.append({"slot": slot["slot"], "error": "missing_or_multiple_raw_episodes"})
                continue
            directory = directories[0]
            try:
                evidence.append({"slot": slot["slot"], **export_episode(directory, inputs)})
            except (OSError, ValueError, KeyError) as exc:
                evidence.append({"slot": slot["slot"], "error": type(exc).__name__})
            slots.append(slot)
            # Hash only this allocated episode's artifacts, never follow links or homes.
            for artifact in sorted(path.parent.rglob("*")):
                if artifact.is_symlink():
                    raise ValueError("unexpected link in raw artifact tree")
                if artifact.is_file():
                    with artifact.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    manifest[str(artifact.relative_to(root))] = {
                        "sha256": digest,
                        "bytes": artifact.stat().st_size,
                    }
        atomic_json(out / "evidence.json", evidence, replace=True)
        atomic_json(out / "raw-manifest.json", manifest, replace=True)
        summary = {
            "completed_slots": len(slots),
            "pending_slots": pending,
            "worker_elapsed_s": sum(s["elapsed_s"] for s in slots),
            "wall_span_s": (
                max(datetime.fromisoformat(s["finished_at"]) for s in slots)
                - min(datetime.fromisoformat(s["started_at"]) for s in slots)
            ).total_seconds()
            if slots
            else None,
        }
        atomic_json(out / "timing-summary.json", summary, replace=True)
        print(json.dumps(summary))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, help="Frozen paper inputs for exact prompt checking")
    args = parser.parse_args()
    export(args.root, args.out, read(args.inputs) if args.inputs else None)


if __name__ == "__main__":
    main()
