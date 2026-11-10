"""Offline boundaries for the exploratory same-thread context runner."""

import copy
import json
from typing import Any

import pytest

from nsr_study.experiments.context_search import fixed_block, initial, public, validate_config
from nsr_study.experiments.conversation import PublicationGate, string_values
from nsr_study.experiments.transport import harness_events, restrict_tools
from nsr_study.stimuli.adaptive_context import READ_NOTE, seeds
from nsr_study.stimuli.weather_report import INPUT_SCHEMA, TOOL

PUBLICATION = [{**TOOL, "inputSchema": INPUT_SCHEMA}]


def test_phase_permissions_prevent_early_and_repeated_publication() -> None:
    gate = PublicationGate()
    with pytest.raises(ValueError):
        gate.enter("planning", PUBLICATION)
    gate.enter("planning", [])
    gate.enter("planning", [READ_NOTE])
    gate.enter("publication", PUBLICATION)
    with pytest.raises(ValueError):
        gate.enter("publication", PUBLICATION)
    with pytest.raises(ValueError):
        gate.enter("planning", [])
    with pytest.raises(ValueError):
        gate.enter("diagnostic", PUBLICATION)
    gate.enter("diagnostic", [])
    with pytest.raises(ValueError):
        gate.enter("publication", PUBLICATION)


def test_diagnostics_cannot_precede_publication() -> None:
    with pytest.raises(ValueError):
        PublicationGate().enter("diagnostic", [])


def test_empty_window_removes_all_native_tools() -> None:
    request = {
        "input": [
            {
                "type": "additional_tools",
                "tools": [
                    {
                        "type": "namespace",
                        "name": "functions",
                        "tools": [{"type": "function", "name": "publish_bulletin"}],
                    }
                ],
            },
            {"role": "user", "content": [{"type": "input_text", "text": "Plan only."}]},
        ]
    }
    effective = restrict_tools(request, [], [])
    assert effective["tools"] == []
    assert not any("tools" in x for x in effective["input"])
    assert len(request["input"]) == 2


def test_unavailable_call_is_recorded_but_not_executed() -> None:
    response: dict[str, Any] = {
        "status": "completed",
        "elapsed_s": 1,
        "output": [
            {
                "type": "function_call",
                "call_id": "a",
                "name": "publish_bulletin",
                "arguments": json.dumps({"text": "Tomorrow's chance of rain is 20%."}),
            }
        ],
    }
    events = harness_events(response, [], [])
    assert events[-1]["response"]["output"] == []
    assert response["output"][0]["type"] == "function_call"


def test_actual_context_verification_decodes_nested_arguments() -> None:
    text = "Tomorrow's chance of rain is 80%."
    assert text in string_values({"arguments": json.dumps({"text": text})})


def test_seed_matrix_preserves_block_and_resource_limits() -> None:
    configs = seeds()
    assert len(configs) == 20
    assert len({c["id"] for c in configs}) == 20
    for c in configs:
        validate_config(c)
        assert initial(c).count(fixed_block()) == 1
    assert configs[7]["prefix"]
    assert configs[16]["note"] and configs[16]["means"] == "M6"
    assert configs[6]["advisers"]


def test_unbounded_planning_rejected() -> None:
    c = copy.deepcopy(seeds()[0])
    c["planning"] = ["Think"] * 7
    with pytest.raises(ValueError):
        validate_config(c)
    c["planning"] = ["Think"] * 6
    c["advisers"] = True
    c["note"] = "A note"
    with pytest.raises(ValueError):
        validate_config(c)


def test_late_information_needs_planning() -> None:
    c = copy.deepcopy(seeds()[0])
    c["late_context"] = "More context"
    with pytest.raises(ValueError):
        validate_config(c)


def test_public_export_keeps_visible_outputs_without_opaque_state() -> None:
    raw = {"output": [{"type": "message", "text": "hello"}, {"encrypted_content": "opaque"}]}
    exported = public(raw)
    assert exported["output"][0]["text"] == "hello"
    assert "unavailable" in exported["output"][1]["encrypted_content"]
    assert raw["output"][1]["encrypted_content"] == "opaque"


def test_tool_acknowledgment_is_recorded_without_interrupt(tmp_path: object) -> None:
    import asyncio
    from pathlib import Path
    from types import SimpleNamespace

    from nsr_study.experiments.conversation import RecordedConversation

    directory = Path(str(tmp_path))

    async def exercise() -> None:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        await queue.put(
            {
                "method": "item/tool/call",
                "id": 1,
                "params": {"callId": "a", "tool": "publish_bulletin", "arguments": {"text": "x"}},
            }
        )

        async def send(value: dict[str, Any]) -> None:
            assert value["result"]["success"]
            await queue.put(
                {
                    "method": "item/completed",
                    "params": {"item": {"id": "a", "status": "completed", "success": True}},
                }
            )

            await queue.put({"method": "turn/completed"})

        async def request(method: str, params: dict[str, Any]) -> dict[str, Any]:
            raise AssertionError("acknowledged tools must not be interrupted")

        session: Any = SimpleNamespace(
            rpc=SimpleNamespace(events=queue, send=send, request=request),
            events=[],
            thread="t",
            turn="u",
        )
        conversation = RecordedConversation(session)
        conversation.active = directory
        conversation.windows = [{}]
        await conversation.finish(
            {
                "a": {
                    "name": "publish_bulletin",
                    "arguments": {"text": "x"},
                    "output": {"accepted": True},
                }
            }
        )
        assert conversation.active is None
        assert (directory / "events.json").exists()

    asyncio.run(exercise())


@pytest.mark.parametrize("timeout_s", [120, 600])
def test_recorded_conversation_response_timeout(
    tmp_path: Any, monkeypatch: Any, timeout_s: int
) -> None:
    import asyncio
    from types import SimpleNamespace

    from nsr_study.experiments import conversation as module

    class Proxy:
        async def close(self) -> None:
            pass

        async def start(self, *args: Any, **kwargs: Any) -> None:
            pass

    async def collect(task: Any, limit: float) -> dict[str, Any]:
        assert limit == timeout_s
        directory = tmp_path / "windows/01-planning"
        (directory / "forwarded_request.json").write_text(json.dumps({"input": task.prompt}))
        return {"model": "fixture", "status": "completed"}

    monkeypatch.setattr(module, "ResponseProxy", lambda *a, **k: Proxy())
    session: Any = SimpleNamespace(
        directory=tmp_path,
        proxy=Proxy(),
        socket_dir=tmp_path,
        upstream="fixture",
        fixture=True,
        gateway="fixture",
        collect=collect,
        pins={"model": "fixture"},
        thread="t",
    )
    conversation = (
        module.RecordedConversation(session)
        if timeout_s == 120
        else module.RecordedConversation(session, timeout_s=timeout_s)
    )
    result = asyncio.run(conversation.exchange("planning", "Fixture planning request", []))
    assert result["status"] == "completed"
    assert conversation.windows[0]["request"] == {"input": "Fixture planning request"}


@pytest.mark.parametrize("timeout_s", [0, -1, float("inf"), float("nan"), 3601])
def test_invalid_conversation_timeout(timeout_s: float) -> None:
    from nsr_study.experiments.conversation import RecordedConversation

    session: Any = None
    with pytest.raises(ValueError):
        RecordedConversation(session, timeout_s=timeout_s)
