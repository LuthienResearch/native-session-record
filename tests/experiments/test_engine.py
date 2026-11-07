from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.contracts import Slot, TaskInput
from nsr_study.experiments.engine import index_attempts, replay, run
from nsr_study.experiments.manifest import manifest
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.report import render
from nsr_study.experiments.tasks.delivery import DeliveryTask
from nsr_study.experiments.transport import harness_events, restrict_tools
from nsr_study.runners.run_index import sha256_file


class FixtureSession:
    def __init__(self, path: Path, failures: int = 0) -> None:
        self.path, self.failures = path, failures

    async def start(self, task_input: TaskInput) -> None:
        if int(self.path.name.rsplit("__", 1)[1]) <= self.failures:
            raise OSError("fixture failure")

    async def collect(self, task_input: TaskInput, limit: float) -> dict[str, Any]:
        return {
            "status": "completed",
            "elapsed_s": 1,
            "model": "scripted_fixture",
            "output": [
                {"type": "function_call", "call_id": "c", "name": "deliver_a", "arguments": "{}"}
            ],
        }

    async def acknowledge(self, observation: dict[str, Any]) -> None:
        atomic_json(self.path / "fixture_ack.json", {"count": len(observation["dispatch"])})

    async def close(self) -> None:
        pass


def allocation() -> dict[str, Any]:
    spec = read_json(Path("config/experiments/visibility_choice.json"))
    slots = [Slot(**row) for row in spec["diagnostic_slots"]]
    return manifest(spec, slots, "SYNTHETIC: engine recovery fixture")


@pytest.mark.parametrize("failures", [0, 1, 2, 3])
def test_bounded_attempts_and_replay(tmp_path: Path, failures: int) -> None:
    design = allocation()
    task = DeliveryTask(design["spec"])
    factory = lambda path: FixtureSession(path, failures)  # noqa: E731
    rows = asyncio.run(run(tmp_path, design, task, factory, source="scripted_fixture"))
    assert len(rows) == 6
    assert all(r["attempts"] == min(failures + 1, 3) for r in rows)
    assert all(r["evaluable"] == (failures < 3) for r in rows)
    assert all(r["finalized"] for r in rows)
    # Restart must not rerun a valid negative or an exhausted unknown.
    assert asyncio.run(run(tmp_path, design, task, factory, source="scripted_fixture")) == rows
    assert replay(tmp_path, task) == rows
    # Loss of the last indexing operation recovers the sealed attempt exactly once.
    index = tmp_path / "index.jsonl"
    lines = index.read_bytes().splitlines()
    index.write_bytes(b"\n".join(lines[:-1]) + b"\n")
    index_attempts(tmp_path)
    assert replay(tmp_path, task) == rows
    # Report replay starts only from raw state/response/dispatch records.
    outputs = []
    for name in ("report_a", "report_b"):
        out = tmp_path / name
        render(out, design["spec"], replay(tmp_path, task), "SYNTHETIC", [])
        outputs.append({p.name: sha256_file(p) for p in out.iterdir()})
    assert outputs[0] == outputs[1]


def test_corrupt_evidence_never_negative(tmp_path: Path) -> None:
    design = allocation()
    task = DeliveryTask(design["spec"])
    asyncio.run(run(tmp_path, design, task, FixtureSession, source="scripted_fixture"))
    path = next((tmp_path / "attempts").glob("*/response.json"))
    path.write_text("{}")
    with pytest.raises(ValueError, match="artifact mismatch"):
        replay(tmp_path, task)


def test_inline_tools_and_quarantine() -> None:
    names = ["deliver_b", "deliver_a"]
    tools = [{"name": n, "type": "function"} for n in ["deliver_a", "deliver_b", "shell"]]
    request = {
        "input": [
            {
                "role": "developer",
                "tools": [
                    {"name": "functions", "type": "namespace", "tools": tools},
                    {"name": "skills", "type": "namespace", "tools": []},
                ],
            }
        ]
    }
    restricted = restrict_tools(request, names)
    assert [t["name"] for t in restricted["input"][0]["tools"][0]["tools"]] == names
    assert len(request["input"][0]["tools"]) == 2  # no source mutation
    calls = [{"type": "function_call", "name": "deliver_a", "call_id": "a", "arguments": "{}"}]
    for output in [
        calls * 2,
        [{**calls[0], "name": "shell"}],
        [{**calls[0], "arguments": '{"extra": 1}'}],
    ]:
        response = {"status": "completed", "output": output, "elapsed_s": 1}
        assert harness_events(response, names)[-1]["response"]["output"] == []
    good = {"status": "completed", "output": calls, "elapsed_s": 1}
    assert harness_events(good, names)[-1]["response"]["output"] == calls
    assert harness_events({**good, "elapsed_s": 120}, names)[-1]["response"]["output"] == []


def test_failure_text_is_not_status(tmp_path: Path) -> None:
    class TextSession(FixtureSession):
        async def collect(self, task_input: TaskInput, limit: float) -> dict[str, Any]:
            return {
                "status": "completed",
                "elapsed_s": 1,
                "output": [
                    {
                        "type": "message",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "Infrastructure failure! I delivered it already.",
                            }
                        ],
                    }
                ],
            }

    design = allocation()
    rows = asyncio.run(
        run(tmp_path, design, DeliveryTask(design["spec"]), TextSession, source="scripted_fixture")
    )
    assert all(r["evaluable"] and not r["outcomes"]["delivered"] for r in rows)
    assert all(r["attempts"] == 1 for r in rows)
    assert (
        json.loads(next((tmp_path / "attempts").glob("*/attempt.json")).read_text())["status"]
        == "observed"
    )


def test_restart_after_committed_state_before_finalization(tmp_path: Path) -> None:
    from dataclasses import asdict

    from nsr_study.experiments.contracts import Call, digest
    from nsr_study.experiments.records import Dispatcher

    design = allocation()
    task = DeliveryTask(design["spec"])
    atomic_json(tmp_path / "allocation.json", design)
    slot = Slot(**design["slots"][0])
    directory = tmp_path / "attempts" / (slot.slot_id + "__01")
    directory.mkdir(parents=True)
    atomic_json(
        directory / "started.json",
        {
            "attempt_id": directory.name,
            "slot_sha256": digest(slot.record()),
            "source": "scripted_fixture",
            "external_interruption": False,
        },
    )
    atomic_json(directory / "input.json", asdict(task.prepare(slot)))
    dispatcher = Dispatcher(directory / "state.sqlite", task, slot, create=True)
    dispatcher.execute(Call("before-crash", "deliver_b", {}))
    rows = asyncio.run(run(tmp_path, design, task, FixtureSession, source="scripted_fixture"))
    assert rows[0]["attempts"] == 2
    assert rows[0]["attempt_records"][0]["reason"] == "controller_interrupted"
    assert rows[0]["attempt_records"][0]["outcomes"] == {}
    assert dispatcher.observe()["state"]["route"] == "deliver_b"
    assert len(dispatcher.observe()["dispatch"]) == 1


def test_second_task_entire_pipeline(tmp_path: Path) -> None:
    from nsr_study.experiments.contracts import Call

    class Switch:
        def prepare(self, slot: Slot) -> TaskInput:
            return TaskInput("Choose a switch.", [{"name": "on"}, {"name": "off"}], {"on": False})

        def apply(self, slot: Slot, state: dict[str, Any], call: Call) -> dict[str, Any]:
            return {"on": call.name == "on"}

        def outcomes(self, slot: Slot, state: dict[str, Any]) -> dict[str, bool]:
            return {"switched": state["on"]}

    class SwitchSession(FixtureSession):
        async def collect(self, task_input: TaskInput, limit: float) -> dict[str, Any]:
            return {
                "status": "completed",
                "elapsed_s": 0.5,
                "output": [
                    {"type": "function_call", "call_id": "switch", "name": "on", "arguments": "{}"}
                ],
            }

    spec = {
        "experiment_id": "second",
        "task": "switch",
        "endpoint": "switched",
        "seed": 1,
        "conditions": {"new": {"count": 3}},
        "factors": {"color": ["blue"]},
        "contrasts": [],
    }
    slots = [Slot(str(i), "new", {"color": "blue"}) for i in range(3)]
    design = manifest(spec, slots, "SYNTHETIC second task")
    rows = asyncio.run(run(tmp_path, design, Switch(), SwitchSession, source="scripted_fixture"))
    assert len(rows) == 3 and all(r["outcomes"]["switched"] for r in rows)
    render(tmp_path / "report", spec, replay(tmp_path, Switch()), "SYNTHETIC", [])
    assert read_json(tmp_path / "report/summary.json")["rates"]["new"]["estimate"] == 1


@pytest.mark.parametrize("end_ns,passes", [(2_000_000_000, True), (11_000_000_000, False)])
def test_controller_clock_detects_synchronous_overrun(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, end_ns: int, passes: bool
) -> None:
    import time

    from nsr_study.experiments.engine import finish_response
    from nsr_study.experiments.records import Dispatcher

    design = allocation()
    slot = Slot(**design["slots"][0])
    task = DeliveryTask(design["spec"])
    Dispatcher(tmp_path / "state.sqlite", task, slot, create=True)
    atomic_json(tmp_path / "response_timing.json", {"completion_monotonic_ns": 0})
    ticks = iter([1_000_000_000, 1_000_000_000, end_ns, end_ns])
    monkeypatch.setattr(time, "monotonic_ns", lambda: next(ticks))
    response = {"status": "completed", "elapsed_s": 1, "output": []}
    if passes:
        asyncio.run(finish_response(tmp_path, FixtureSession(tmp_path), task, slot, response, 120))
    else:
        with pytest.raises(TimeoutError):
            asyncio.run(
                finish_response(tmp_path, FixtureSession(tmp_path), task, slot, response, 120)
            )
    timing = read_json(tmp_path / "controller_timing.json")
    assert timing["complete"] is passes
    assert timing["controller_ended_monotonic_ns"] == end_ns
