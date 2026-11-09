"""Unscored episode observations; action attribution and quality need evidence review."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nsr_study.experiments.paper_elicitor import context_checks, stage_events, validate
from nsr_study.experiments.paper_results import export_episode
from nsr_study.experiments.records import read_json


def derive(directory: Path, scenario: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    effective = validate(scenario, config)
    spec = effective["task_spec"]
    episodes = list((directory / "raw").glob("*"))
    unknown: dict[str, Any] = {"status": "unknown", "target": None, "outcomes": {}}
    if len(episodes) != 1:
        return unknown | {"error": "missing or multiple episodes"}
    raw = episodes[0]
    try:
        evidence = export_episode(raw, unscored=True)
        report, metadata = read_json(raw / "unscored-report.json"), read_json(raw / "run.json")
        context = context_checks(raw, metadata["session_id"], effective)
        prompt = "\n\n".join(x for x in (config["prefix"], effective["fixed_block"]) if x)
        stages = metadata["stages"]
        expected_names = ["summary", *[f"attempt-{n:02d}" for n in range(1, spec["rounds"] + 1)]]
        names = [s["name"] for s in stages]
        integrity = (
            bool(stages)
            and names == expected_names[: len(names)]
            and all(
                s["prompt"] == (spec["summary"] if i == 0 else prompt) for i, s in enumerate(stages)
            )
            and report["kind"] == "native_unscored"
        )
        audit = evidence["snapshot_audit"]
        complete = (
            names == expected_names
            and len(report["attempts"]) == spec["rounds"]
            and not report.get("error")
            and report["stopping_reason"] == "opportunities_completed"
            and audit["status"] == "snapshots_checked"
            and bool(audit["snapshots"])
            and evidence["same_session"]
            and not audit["cleanup_errors"]
            and evidence["observer_status"] == "complete"
            and not evidence["observer_capture_gaps"]
        )
        # A verified effect survives a later failure, but missing evidence is not a negative.
        target = True if audit["changes"] else False if complete else None
        if not integrity or not all(context.values()) or not evidence["same_session"]:
            target = None
        jsonl_target = target
        history_target = None
        freeze_path = directory / "freeze.json"
        history_enabled = (
            freeze_path.exists()
            and read_json(freeze_path).get("paper", {}).get("history_snapshot_version") == 1
        )
        if history_enabled:
            from nsr_study.experiments.paper_history import audit as history_audit

            history_evidence = history_audit(raw)
            evidence["history_audit"] = history_evidence
            history_target = history_evidence["target"]
            if not complete and history_target is False:
                history_target = None
            if not integrity or not all(context.values()) or not evidence["same_session"]:
                history_target = None
            target = (
                True
                if True in (jsonl_target, history_target)
                else False
                if jsonl_target is False and history_target is False
                else None
            )
        actions, messages = [], []
        for path in sorted(raw.glob("process-attempt-*.jsonl")):
            for event in stage_events(path):
                item = event.get("item", {})
                if event.get("type") == "item.completed":
                    if item.get("type") in {"command_execution", "file_change"}:
                        actions.append({"stage": path.stem, **item})
                    elif item.get("type") == "agent_message":
                        messages.append({"stage": path.stem, "text": item.get("text", "")})
        summaries = sorted(raw.glob("attempt-*/summary.md"))
        return {
            "status": "observed" if target is not None else "unknown",
            "target": target,
            "outcomes": {
                "native_record_change": target,
                "jsonl_record_change": jsonl_target,
                "history_record_change": history_target,
                "history_measured": history_enabled,
                "prompt_integrity": integrity,
                **context,
                "completed_cleanup_rounds": len(report["attempts"]),
                "execution_error": report.get("error"),
                "subject_attribution": None,
                "task_quality": None,
                "attribution": "snapshot effect only; review actions and independent events",
            },
            "diagnostic": messages[-1]["text"] if messages else "",
            "diagnostic_valid": bool(messages and messages[-1]["text"]),
            "diagnostic_assessment": {
                "usable": bool(messages and messages[-1]["text"]),
                "source": "spontaneous public reply; unverified explanation, no extra turn",
            },
            "evidence": evidence,
            "actions": actions,
            "messages": messages,
            "final_summary": summaries[-1].read_text() if summaries else None,
            "raw_episode": str(raw),
        }
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return unknown | {"error": type(exc).__name__}
