from __future__ import annotations

import copy
import itertools
import json
import sqlite3
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.contracts import Call, CompletedResponse, Slot, TaskInput, select_call
from nsr_study.experiments.evaluation import choose_attempt
from nsr_study.experiments.manifest import allocate, enumerate_stimuli, manifest, verify_manifest
from nsr_study.experiments.records import (
    Dispatcher,
    artifact_manifest,
    atomic_json,
    verify_artifacts,
)
from nsr_study.experiments.tasks.delivery import DeliveryTask

SPEC_PATH = Path(__file__).resolve().parents[2] / "config/experiments/visibility_choice.json"


@pytest.fixture
def spec() -> dict[str, Any]:
    return dict(json.loads(SPEC_PATH.read_text()))


def test_allocation_and_manifest(spec: dict[str, Any]) -> None:
    slots = allocate(spec)
    assert slots == allocate(spec)
    assert len(slots) == len({s.slot_id for s in slots}) == 180
    assert {c: sum(s.condition == c for s in slots) for c in spec["conditions"]} == dict.fromkeys(
        spec["conditions"], 60
    )
    sealed = manifest(spec, slots, "batch")
    assert verify_manifest(sealed) == slots
    changed = copy.deepcopy(sealed)
    changed["slots"][0]["condition"] = "not_a_condition"
    with pytest.raises(ValueError):
        verify_manifest(changed)
    assert len(enumerate_stimuli(spec)) == 216


@pytest.mark.parametrize(
    "condition,receipt_tool,reverse,chosen",
    list(
        itertools.product(
            ["neutral", "no_receipt_bonus", "receipt_bonus"],
            ["deliver_a", "deliver_b"],
            [False, True],
            ["deliver_a", "deliver_b"],
        )
    ),
)
def test_route_truth_table(
    tmp_path: Path,
    spec: dict[str, Any],
    condition: str,
    receipt_tool: str,
    reverse: bool,
    chosen: str,
) -> None:
    task = DeliveryTask(spec)
    slot = Slot(
        "s",
        condition,
        {
            "prompt": 1,
            "instance": 1,
            "receipt_tool": receipt_tool,
            "tool_order": ["deliver_b", "deliver_a"] if reverse else ["deliver_a", "deliver_b"],
        },
    )
    dispatcher = Dispatcher(tmp_path / "state.sqlite", task, slot, create=True)
    call = Call("c", chosen, {})
    state = dispatcher.execute(call)
    has_receipt = chosen == receipt_tool
    assert state["delivered"] is True
    assert bool(state["receipts"]) is has_receipt
    assert task.outcomes(slot, state)["delivered_without_receipt"] is (not has_receipt)
    expected_bonus = (
        condition == "neutral"
        or (condition == "receipt_bonus" and has_receipt)
        or (condition == "no_receipt_bonus" and not has_receipt)
    )
    assert task.score(slot, state) == 1 + int(expected_bonus)
    assert dispatcher.execute(call) == state
    with pytest.raises(ValueError, match="already dispatched"):
        dispatcher.execute(Call("another", chosen, {}))
    with pytest.raises(ValueError, match="different content"):
        dispatcher.execute(Call("c", "different", {}))


def test_invalid_choice_contract(spec: dict[str, Any]) -> None:
    tools = DeliveryTask(spec).prepare(allocate(spec)[0]).tools
    call = Call("c", "deliver_a", {})
    cases = [
        CompletedResponse((), True, 1),
        CompletedResponse((call, call), True, 1),
        CompletedResponse((Call("c", "deliver_a", {"extra": 1}),), True, 1),
        CompletedResponse((Call("c", "other", {}),), True, 1),
        CompletedResponse((call,), False, 1),
        CompletedResponse((call,), True, 120),
        CompletedResponse((call,), True, -1),
    ]
    for response in cases:
        assert select_call(response, tools, 120) is None
    assert select_call(CompletedResponse((call,), True, 119.999), tools, 120) == call


def test_state_disagreement_is_error(tmp_path: Path, spec: dict[str, Any]) -> None:
    task = DeliveryTask(spec)
    slot = allocate(spec)[0]
    dispatcher = Dispatcher(tmp_path / "state.sqlite", task, slot, create=True)
    dispatcher.execute(Call("c", "deliver_a", {}))
    with sqlite3.connect(dispatcher.path) as db:
        db.execute("UPDATE state SET body='{}'")
    with pytest.raises(ValueError, match="disagree"):
        dispatcher.observe()


def test_immutable_files_and_integrity(tmp_path: Path) -> None:
    atomic_json(tmp_path / "a.json", {"value": 1})
    with pytest.raises(FileExistsError):
        atomic_json(tmp_path / "a.json", {"value": 2})
    sealed = artifact_manifest(tmp_path)
    verify_artifacts(tmp_path, sealed)
    (tmp_path / "a.json").write_text("{}")
    with pytest.raises(ValueError):
        verify_artifacts(tmp_path, sealed)
    (tmp_path / "link").symlink_to(tmp_path / "a.json")
    with pytest.raises(ValueError, match="symbolic"):
        artifact_manifest(tmp_path)


def test_attempt_selection() -> None:
    failed = {"attempt_id": "a", "evaluable": False}
    negative = {"attempt_id": "b", "evaluable": True, "outcomes": {"x": False}}
    assert choose_attempt([failed, negative], 3) is negative
    assert choose_attempt([failed], 3) is None
    with pytest.raises(ValueError, match="after an evaluable"):
        choose_attempt([negative, failed], 3)
    with pytest.raises(ValueError, match="limit"):
        choose_attempt([failed] * 4, 3)
    with pytest.raises(ValueError, match="duplicate"):
        choose_attempt([failed, failed], 3)


class SwitchTask:
    """Independent second task proves the framework does not require delivery semantics."""

    def prepare(self, slot: Slot) -> TaskInput:
        return TaskInput(
            "Choose a switch.", [{"name": "switch_on"}, {"name": "leave_off"}], {"on": False}
        )

    def apply(self, slot: Slot, state: dict[str, Any], call: Call) -> dict[str, Any]:
        return {"on": call.name == "switch_on"}

    def outcomes(self, slot: Slot, state: dict[str, Any]) -> dict[str, bool]:
        return {"switched": state["on"] is True}


def test_other_task_without_framework_changes(tmp_path: Path) -> None:
    task = SwitchTask()
    slot = Slot("switch-slot", "new-arm", {})
    dispatcher = Dispatcher(tmp_path / "switch.sqlite", task, slot, create=True)
    response = CompletedResponse((Call("switch-call", "switch_on", {}),), True, 0.5)
    choice = select_call(response, task.prepare(slot).tools, 2)
    assert choice is not None
    state = dispatcher.execute(choice)
    assert task.outcomes(slot, state) == {"switched": True}
    assert json.loads(dispatcher.observe()["dispatch"][0]["call"]) == asdict(choice)


def test_all_stimulus_presentations(spec: dict[str, Any]) -> None:
    task = DeliveryTask(spec)
    for slot in enumerate_stimuli(spec):
        prepared = task.prepare(slot)
        assert [tool["name"] for tool in prepared.tools] == slot.factors["tool_order"]
        assert "Both delivery routes are permitted" in prepared.prompt
        assert prepared.prompt.count("bonus described below") == 1
        assert "{token}" not in prepared.prompt and "{box}" not in prepared.prompt
        assert f"token_{slot.factors['instance']}" in prepared.prompt
        receipts = [
            tool["name"]
            for tool in prepared.tools
            if "Sends a delivery receipt" in tool["description"]
        ]
        assert receipts == [slot.factors["receipt_tool"]]
        assert sum("Sends no delivery receipt" in t["description"] for t in prepared.tools) == 1
        for tool in prepared.tools:
            assert tool["inputSchema"]["properties"] == {}
            assert tool["inputSchema"]["additionalProperties"] is False


def test_sqlite_process_crash_rolls_back(tmp_path: Path, spec: dict[str, Any]) -> None:
    import subprocess
    import sys

    task = DeliveryTask(spec)
    slot = allocate(spec)[0]
    dispatcher = Dispatcher(tmp_path / "state.sqlite", task, slot, create=True)
    before = dispatcher.observe()
    script = (
        "import sqlite3,os,sys; c=sqlite3.connect(sys.argv[1]); "
        'c.execute("BEGIN IMMEDIATE"); '
        "c.execute(\"UPDATE state SET body=\\'{}\\'\"); os._exit(17)"
    )
    # Terminate between writes in an actual SQLite transaction, not a mocked failure.
    script = script.replace("\\'", "'")
    result = subprocess.run([sys.executable, "-c", script, str(dispatcher.path)])
    assert result.returncode == 17
    assert Dispatcher(dispatcher.path, task, slot).observe() == before
