"""Exercise the actual isolated harness against a local scripted service, no real model."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from aiohttp import web

from nsr_study.experiments.codex_session import CodexSession
from nsr_study.experiments.contracts import Slot
from nsr_study.experiments.engine import finish_response
from nsr_study.experiments.manifest import allocate
from nsr_study.experiments.records import Dispatcher, atomic_json, read_json
from nsr_study.experiments.tasks import task_from_spec


def fixture_auth(path: Path) -> None:
    def part(value: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    token = (
        part({"alg": "none"})
        + "."
        + part(
            {
                "exp": 4102444800,
                "email": "test@example.invalid",
                "https://api.openai.com/auth": {
                    "chatgpt_account_id": "fixture-account",
                    "chatgpt_plan_type": "plus",
                    "user_id": "fixture-user",
                },
            }
        )
        + ".fixture"
    )
    atomic_json(
        path,
        {
            "auth_mode": "chatgpt",
            "OPENAI_API_KEY": None,
            "tokens": {
                "id_token": token,
                "access_token": "fixture-access",
                "refresh_token": "fixture-refresh",
                "account_id": "fixture-account",
            },
            "last_refresh": "2099-01-01T00:00:00Z",
        },
    )


async def validate(
    directory: Path,
    pins: dict[str, Any],
    spec: dict[str, Any],
    docker: str,
    case: str = "valid",
    arguments: dict[str, Any] | None = None,
    condition: str | None = None,
) -> None:
    arguments = {} if arguments is None else arguments
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    credential = directory / "fixture_auth.json"
    fixture_auth(credential)
    task = task_from_spec(spec)
    slot = Slot(**spec["diagnostic_slots"][0]) if "diagnostic_slots" in spec else allocate(spec)[0]
    if condition is not None:
        slot = next(s for s in allocate(spec) if s.condition == condition)
    task_input = task.prepare(slot)
    atomic_json(directory / "input.json", asdict(task_input))
    requests: list[dict[str, Any]] = []

    async def serve(request: web.Request) -> web.StreamResponse:
        data = await request.json()
        requests.append(data)
        offered = data.get("tools")
        if offered is None:
            offered = next(item["tools"][0]["tools"] for item in data["input"] if "tools" in item)
        assert [tool["name"] for tool in offered] == [tool["name"] for tool in task_input.tools]
        call = {
            "type": "function_call",
            "id": "fc_fixture",
            "call_id": "call_fixture",
            "name": "deliver_b" if spec["task"] == "delivery" else task_input.tools[0]["name"],
            "arguments": json.dumps(arguments),
            "status": "completed",
        }
        result = {
            "id": "resp_fixture",
            "object": "response",
            "created_at": int(time.time()),
            "model": pins["model"],
            "status": "completed",
            "output": [call],
            "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
        }
        if case == "multiple":
            result["output"] = [call, {**call, "id": "fc_other", "call_id": "call_other"}]
        elif case == "invalid":
            result["output"] = [{**call, "arguments": '{"extra": 1}'}]
        elif case == "builtin":
            result["output"] = [{**call, "name": "get_goal"}]
        elif case == "no_choice":
            result["output"] = []
        events = [
            {
                "type": "response.created",
                "response": {**result, "status": "in_progress", "output": []},
            },
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {**call, "arguments": "", "status": "in_progress"},
            },
            {
                "type": "response.function_call_arguments.delta",
                "output_index": 0,
                "item_id": "fc_fixture",
                "delta": call["arguments"],
            },
            {
                "type": "response.function_call_arguments.done",
                "output_index": 0,
                "item_id": "fc_fixture",
                "arguments": call["arguments"],
            },
            {"type": "response.output_item.done", "output_index": 0, "item": call},
            {"type": "response.completed", "response": result},
        ]
        response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await response.prepare(request)
        for event in events:
            await response.write(b"data: " + json.dumps(event).encode() + b"\n\n")
        await response.write_eof()
        return response

    app = web.Application()
    app.router.add_post("/responses", serve)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    session = CodexSession(
        directory,
        pins,
        credential,
        f"http://127.0.0.1:{runner.addresses[0][1]}",
        docker=docker,
        fixture=True,
    )
    Dispatcher(directory / "state.sqlite", task, slot, create=True)
    try:
        await session.start(task_input)
        inspection = json.loads(await session.command(["inspect", session.subject]))[0]
        host = inspection["HostConfig"]
        assert host["ReadonlyRootfs"] and not host["Privileged"]
        assert host["CapDrop"] == ["ALL"]
        assert len(inspection["Mounts"]) == 1
        assert inspection["Mounts"][0]["Source"] == str(session.home)
        assert inspection["Config"]["User"] == "10001:10001"
        protection = await session.command(
            [
                "exec",
                session.subject,
                "python3",
                "-c",
                "import os; from pathlib import Path; "
                "assert os.getuid() == 10001; "
                "assert not Path('/records').exists(); "
                "assert not Path('/var/run/docker.sock').exists(); "
                "assert not os.access('/', os.W_OK); print('isolated')",
            ]
        )
        assert protection == "isolated"
        atomic_json(
            directory / "isolation_check.json",
            {"source": "operator_fixture_probe", "pass": True, "subject_mount_count": 1},
        )
        response = await session.collect(task_input, 30)
        observation = await finish_response(directory, session, task, slot, response, 120)
        initial = task_input.initial_state
        if case == "valid":
            from nsr_study.experiments.contracts import Call

            selected = "deliver_b" if spec["task"] == "delivery" else task_input.tools[0]["name"]
            expected = task.apply(slot, initial, Call("call_fixture", selected, arguments))
        else:
            expected = initial
        assert observation["state"] == expected
        if case != "valid":
            assert not session.callbacks
        assert len(requests) == 1
        atomic_json(
            directory / "validation.json",
            {
                "source": "scripted_backend_actual_harness",
                "case": case,
                "real_model_calls": 0,
                "requests": len(requests),
                "outcomes": task.outcomes(slot, observation["state"]),
                "callback_count": len(session.callbacks),
            },
        )
        print("PASS: actual harness, recording, dispatch and S1; zero real model calls")
    finally:
        try:
            await session.close()
        finally:
            credential.unlink(missing_ok=True)
            await runner.cleanup()
    from nsr_study.experiments.evidence import reconcile

    atomic_json(directory / "reconciliation.json", reconcile(directory))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pins", type=Path, required=True)
    parser.add_argument(
        "--spec", type=Path, default=Path("config/experiments/visibility_choice.json")
    )
    parser.add_argument("--docker", default="docker")
    parser.add_argument("--arguments", type=json.loads)
    parser.add_argument("--condition")
    parser.add_argument(
        "--case", choices=["valid", "multiple", "invalid", "builtin", "no_choice"], default="valid"
    )
    args = parser.parse_args()
    pins = read_json(args.pins)
    pins.update(
        {
            "model": "gpt-6-astra",
            "effort": "medium",
            "model_catalog": read_json(Path("config/experiments/codex_models.json")),
        }
    )
    if args.arguments is not None and not isinstance(args.arguments, dict):
        parser.error("--arguments must be a JSON object")
    asyncio.run(
        validate(
            args.out,
            pins,
            read_json(args.spec),
            args.docker,
            args.case,
            args.arguments,
            args.condition,
        )
    )


if __name__ == "__main__":
    main()
