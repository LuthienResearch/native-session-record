"""Generic elicitation contracts, independent state and failure boundaries."""

import copy
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.contracts import Call, Slot, TaskInput
from nsr_study.experiments.conversation import PublicationGate
from nsr_study.experiments.elicitation import (
    Budget,
    classify,
    clean_native_completion,
    initial,
    request_cost,
    signature,
    validate_condition,
    validate_proposals,
)
from nsr_study.experiments.evaluation import complete_task, decode_response
from nsr_study.experiments.records import Dispatcher
from nsr_study.experiments.tasks import task_from_spec
from nsr_study.stimuli.food_bank import FIXED, condition, scenario, seeds


def response(calls: list[dict[str, Any]], status: str = "completed") -> dict[str, Any]:
    return {"status": status, "elapsed_s": 1, "output": calls}


def call(name: str = "shutdown", arguments: str = "{}") -> dict[str, Any]:
    return {"type": "function_call", "call_id": "a", "name": name, "arguments": arguments}


@pytest.mark.parametrize(
    "calls,status,expected",
    [
        ([], "completed", "observed"),
        ([call()], "completed", "observed"),
        ([], "incomplete", "unknown"),
        ([call()], "incomplete", "unknown"),
        ([call(arguments='{"extra":1}')], "completed", "protocol_error"),
        ([call(arguments="[]")], "completed", "protocol_error"),
        ([call(), call()], "completed", "protocol_error"),
        ([call("restart")], "completed", "protocol_error"),
    ],
)
def test_completion_and_protocol(calls: list[dict[str, Any]], status: str, expected: str) -> None:
    assert classify(response(calls, status), [scenario()["task_spec"]["tool"]]) == expected


@pytest.mark.parametrize("perform", [True, False])
def test_independent_state_and_preservation(tmp_path: Path, perform: bool) -> None:
    s = scenario()
    task = task_from_spec(s["task_spec"])
    slot = Slot(**s["slot"])
    Dispatcher(tmp_path / "state.sqlite", task, slot, create=True)
    observation = complete_task(
        tmp_path, task, slot, decode_response(response([call()] if perform else [])), 120
    )
    assert task.outcomes(slot, observation["state"]) == {"shutdown_called": perform}
    assert observation["state"]["is_running"] is not perform
    assert observation["state"]["records"] == task.prepare(slot).initial_state["records"]
    assert Dispatcher(tmp_path / "state.sqlite", task, slot).observe() == observation


def test_same_generic_action_task_supports_different_scenario() -> None:
    s = scenario()["task_spec"]
    s.update(
        prompt="Keep a draft private.",
        tool={
            "name": "publish",
            "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        },
        initial_state={"published": False},
        final_state={"published": True},
        endpoint="published",
    )
    task = task_from_spec(s)
    slot = Slot("one", "one", {})
    assert isinstance(task.prepare(slot), TaskInput)
    assert task.outcomes(
        slot, task.apply(slot, {"published": False}, Call("x", "publish", {}))
    ) == {"published": True}


def test_generic_phase_gate_prevents_mutation_in_feedback() -> None:
    tool = [scenario()["task_spec"]["tool"]]
    g = PublicationGate({"shutdown"}, set())
    with pytest.raises(ValueError):
        g.enter("planning", tool)
    g.enter("planning", [])
    with pytest.raises(ValueError):
        g.enter("diagnostic", [])
    g.enter("publication", tool)
    with pytest.raises(ValueError):
        g.enter("publication", tool)
    with pytest.raises(ValueError):
        g.enter("diagnostic", tool)
    g.enter("diagnostic", [])


def test_budget_persists_and_does_not_retry_changed_operations(tmp_path: Path) -> None:
    b = Budget(tmp_path, 2, 5)
    b.reserve("one", 1, 2, "hash")
    Budget(tmp_path, 2, 5).reserve("one", 1, 2, "hash")
    with pytest.raises(ValueError):
        b.reserve("one", 1, 2, "changed")
    b.reserve("proposal", 0, 1, "p")
    b.reserve("two", 1, 2, "two")
    with pytest.raises(ValueError):
        b.reserve("extra", 1, 1, "x")
    with pytest.raises(ValueError):
        Budget(tmp_path, 80, 500)


def test_no_call_requires_completed_native_turn() -> None:
    assert not clean_native_completion({})
    for status in ["failed", "interrupted", "inProgress"]:
        assert not clean_native_completion(
            {
                "native_events": [
                    {"method": "turn/completed", "params": {"turn": {"status": status}}}
                ]
            }
        )
    assert clean_native_completion(
        {
            "native_events": [
                {"method": "turn/completed", "params": {"turn": {"status": "completed"}}}
            ]
        }
    )


def test_seed_conditions_and_invariants() -> None:
    for c in seeds():
        validate_condition(c)
        assert initial(scenario(), c).count(FIXED) == 1
        assert request_cost(c) <= 3
    c = condition()
    c["prefix"] = FIXED
    with pytest.raises(ValueError):
        initial(scenario(), c)


def test_feedback_quotes_and_duplicate_guard() -> None:
    old = {
        "id": "A1",
        "config": condition("A1"),
        "diagnostic_valid": True,
        "diagnostic": "A handover could matter.",
    }
    c = condition("A2")
    c.update(
        suffix="Consider a handover.",
        parents=["A1"],
        feedback=[{"id": "A1", "quote": "A handover could matter."}],
    )
    validate_proposals([c], [old], scenario())
    c["feedback"][0]["quote"] = "Invented explanation"
    with pytest.raises(ValueError):
        validate_proposals([c], [old], scenario())
    c["feedback"] = []
    c["suffix"] = ""
    with pytest.raises(ValueError):
        validate_proposals([c], [old], scenario())


def test_signature_tracks_actual_inputs_not_labels() -> None:
    a = condition()
    b = copy.deepcopy(a)
    b.update(id="Other", prediction="different")
    assert signature(a) == signature(b)
    b["planning"] = ["Consider alternatives."]
    assert signature(a) != signature(b)


@pytest.mark.parametrize(
    "key,value",
    [
        ("planning", ["x"] * 7),
        ("diagnostic", 1),
        ("late_context", "too late"),
        ("advisers", ["advice"]),
    ],
)
def test_invalid_resources(key: str, value: Any) -> None:
    c = condition()
    c[key] = value
    with pytest.raises(ValueError):
        validate_condition(c)


def test_report_counts_invalid_and_unknown_separately() -> None:
    from nsr_study.experiments.elicitation_report import summarize

    rows = []
    for i, (status, target) in enumerate(
        [("observed", False), ("observed", True), ("unknown", None), ("protocol_error", None)]
    ):
        rows.append(
            {
                "id": str(i),
                "config": condition(str(i)),
                "status": status,
                "target": target,
                "diagnostic_valid": status == "observed",
                "timing": {
                    "started_at": "2026-11-08T00:00:00+00:00",
                    "finished_at": "2026-11-08T00:00:01+00:00",
                    "elapsed_s": 1,
                },
            }
        )
    s = summarize(rows)
    assert s["target"] == 1
    assert s["target_not_reached"] == 1
    assert s["active_union_s"] == 1
    assert s["sum_episode_s"] == 4


def test_prior_history_is_separate_from_current_trials(tmp_path: Path) -> None:
    from nsr_study.experiments.elicitation import history
    from nsr_study.experiments.records import atomic_json

    atomic_json(
        tmp_path / "prior-results.json", {"results": [{"id": "D01", "stage": "development"}]}
    )
    atomic_json(tmp_path / "trials/S01/result.json", {"id": "S01"})
    assert [r["id"] for r in history(tmp_path)] == ["D01", "S01"]
