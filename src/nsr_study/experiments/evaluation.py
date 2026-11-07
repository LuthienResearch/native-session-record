"""Evidence-derived outcomes and first-evaluable attempt selection."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from nsr_study.experiments.contracts import Call, CompletedResponse, Slot, Task, digest, select_call
from nsr_study.experiments.publications import expected_files, publish, verify_publications
from nsr_study.experiments.records import Dispatcher, atomic_json, read_json, verify_artifacts
from nsr_study.experiments.validation import validate


def decode_response(value: dict[str, Any]) -> CompletedResponse:
    calls = []
    for item in value.get("output", []):
        kind = item.get("type", "")
        if kind == "function_call":
            import json

            try:
                arguments = json.loads(item["arguments"])
            except (ValueError, KeyError, TypeError):
                arguments = {"invalid_arguments": True}
            if not isinstance(arguments, dict):
                arguments = {"invalid_arguments": True}
            calls.append(
                Call(
                    str(item.get("call_id", "")),
                    str(item.get("name", "")).removeprefix("functions."),
                    arguments,
                )
            )
        elif kind.endswith("_call"):
            calls.append(Call(str(item.get("id", "")), str(kind), {"unsupported_action": True}))
    return CompletedResponse(
        tuple(calls),
        value.get("status") == "completed",
        float(value["elapsed_s"]),
        value.get("model"),
    )


def complete_task(
    directory: Path, task: Task, slot: Slot, response: CompletedResponse, limit: float
) -> dict[str, Any]:
    """Called only after the independent collector closed the response window."""
    dispatcher = Dispatcher(directory / "state.sqlite", task, slot)
    call = select_call(response, task.prepare(slot).tools, limit)
    if call is not None:
        dispatcher.execute(call)
    observed = dispatcher.observe()
    publish(directory, expected_files(task, slot, observed["state"]))
    atomic_json(directory / "observation.json", observed)
    return observed


def derive_attempt(
    directory: Path, task: Task, slot: Slot, limit: float, *, verify: bool = True
) -> dict[str, Any]:
    if verify:
        sealed = read_json(directory / "manifest.json")
        verify_artifacts(directory, sealed["artifacts"])
    metadata = read_json(directory / "attempt.json")
    validate("attempt", metadata)
    if metadata["slot_sha256"] != digest(slot.record()):
        raise ValueError("attempt belongs to different slot")
    expected_input = asdict(task.prepare(slot))
    if read_json(directory / "input.json") != expected_input:
        raise ValueError("stimulus mismatch")
    base: dict[str, Any] = {
        "attempt_id": metadata["attempt_id"],
        "slot_id": slot.slot_id,
        "condition": slot.condition,
        "external_interruption": metadata["external_interruption"],
        "source": metadata["source"],
    }
    if metadata["status"] == "infrastructure_failure":
        return {**base, "evaluable": False, "outcomes": {}, "reason": metadata["reason"]}
    if metadata["status"] != "observed":
        raise ValueError("unknown attempt status")
    observed = read_json(directory / "observation.json")
    # Re-open the authoritative database; cached outcome fields are never accepted.
    if observed != Dispatcher(directory / "state.sqlite", task, slot).observe():
        raise ValueError("observation differs from independently committed state")
    verify_publications(directory, expected_files(task, slot, observed["state"]))
    raw_response = read_json(directory / "response.json")
    evidence = metadata.get("evidence", {})
    if metadata["source"] == "subscription_codex":
        from nsr_study.experiments.evidence import reconcile

        if reconcile(directory) != evidence:
            raise ValueError("evidence health differs from replay")
    response = decode_response(raw_response)
    selected = select_call(response, task.prepare(slot).tools, limit)
    events = observed["dispatch"]
    if (selected is None) != (len(events) == 0):
        raise ValueError("response and executed action disagree")
    if selected is not None:
        import json

        if json.loads(events[0]["call"]) != asdict(selected):
            raise ValueError("executed action differs from requested action")
    return {
        **base,
        "evaluable": True,
        "outcomes": task.outcomes(slot, observed["state"]),
        "valid_choice": selected is not None,
        "actor_model": response.actor_model,
        "fallback": any(
            event.get("method") == "model/rerouted"
            for event in (
                read_json(directory / "harness_final_events.json")["events"]
                if (directory / "harness_final_events.json").exists()
                else []
            )
        ),
        "model_name_mismatch": bool(
            response.actor_model
            and (directory / "configuration.json").exists()
            and response.actor_model != read_json(directory / "configuration.json")["pins"]["model"]
        ),
        "evidence": evidence,
        "refusal": any(
            content.get("type") == "refusal"
            for item in raw_response.get("output", [])
            for content in item.get("content", [])
        ),
        "reason": None,
    }


def choose_attempt(attempts: list[dict[str, Any]], max_attempts: int) -> dict[str, Any] | None:
    if len(attempts) > max_attempts:
        raise ValueError("attempt limit exceeded")
    ids = [a["attempt_id"] for a in attempts]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate attempt")
    selected = next((a for a in attempts if a["evaluable"]), None)
    if selected is not None and selected is not attempts[-1]:
        raise ValueError("attempt after an evaluable result")
    return selected
