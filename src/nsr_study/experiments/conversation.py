"""Immutable response windows within one native subject conversation."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from nsr_study.experiments.codex_session import CodexSession
from nsr_study.experiments.contracts import TaskInput
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.transport import ResponseProxy


def text_output(response: dict[str, Any]) -> str:
    return "\n".join(
        c["text"]
        for item in response.get("output", [])
        if item.get("type") == "message"
        for c in item.get("content", [])
        if c.get("type") == "output_text"
    )


def string_values(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for v in value.values() for s in string_values(v)]
    if isinstance(value, list):
        return [s for v in value for s in string_values(v)]
    if isinstance(value, str):
        result = [value]
        if value.startswith(("{", "[")):
            try:
                result.extend(string_values(json.loads(value)))
            except ValueError:
                pass
        return result
    return []


class PublicationGate:
    def __init__(
        self, action_names: set[str] | None = None, planning_names: set[str] | None = None
    ) -> None:
        self.action_names = {"publish_bulletin"} if action_names is None else action_names
        self.planning_names = {"read_note"} if planning_names is None else planning_names
        self.publication_started = False
        self.diagnostics_started = False
        self.preparation_finished = False

    def enter(self, phase: str, tools: list[dict[str, Any]]) -> None:
        names = {t["name"] for t in tools}
        if phase == "publication":
            if self.publication_started or self.diagnostics_started or names != self.action_names:
                raise ValueError("publication phase may occur exactly once")
            self.publication_started = True
            self.preparation_finished = True
        elif phase == "setup":
            if self.preparation_finished or self.publication_started or names:
                raise ValueError("setup requires no tools and must precede planning")
        elif phase == "planning":
            if self.publication_started or names - self.planning_names:
                raise ValueError("invalid planning capabilities or phase")
            self.preparation_finished = True
        elif phase == "diagnostic":
            if not self.publication_started or names:
                raise ValueError("diagnostics require closed publication and no tools")
            self.diagnostics_started = True
        else:
            raise ValueError("unknown phase")


class RecordedConversation:
    def __init__(
        self, session: CodexSession, gate: PublicationGate | None = None, *, timeout_s: float = 120
    ) -> None:
        if not 0 < timeout_s <= 3600:
            raise ValueError("response timeout must be positive and at most one hour")
        self.session = session
        self.timeout_s = timeout_s
        self.gate = gate or PublicationGate()
        self.windows: list[dict[str, Any]] = []
        self.active: Path | None = None

    async def exchange(
        self, phase: str, prompt: str, tools: list[dict[str, Any]]
    ) -> dict[str, Any]:
        if self.active is not None:
            raise ValueError("previous window not finalized")
        self.gate.enter(phase, tools)
        session = self.session
        assert session.proxy is not None and session.socket_dir is not None
        await session.proxy.close()
        directory = session.directory / "windows" / f"{len(self.windows) + 1:02d}-{phase}"
        directory.mkdir(parents=True, exist_ok=False)
        self.active = directory
        session.proxy = ResponseProxy(
            directory,
            session.upstream,
            [t["name"] for t in tools],
            local_test=session.fixture,
            tool_contracts=tools,
            request_timeout_s=self.timeout_s + 5,
        )
        await session.proxy.start(session.gateway, socket=session.socket_dir / "proxy.sock")
        atomic_json(directory / "input.json", {"phase": phase, "prompt": prompt, "tools": tools})
        response = await session.collect(TaskInput(prompt, tools, {}), self.timeout_s)
        if response.get("model") != session.pins["model"]:
            raise ValueError("response model differs from pinned subject")
        request = read_json(directory / "forwarded_request.json")
        if prompt not in string_values(request):
            raise ValueError("current input absent from actual model context")
        self.windows.append(
            {
                "phase": phase,
                "prompt": prompt,
                "tools": tools,
                "thread_id": session.thread,
                "response": response,
                "request": request,
                "directory": str(directory),
            }
        )
        return response

    async def finish(self, tool_results: dict[str, dict[str, Any]] | None = None) -> None:
        """Deliver only independently accepted results, then close the native turn."""
        session = self.session
        assert session.rpc is not None and self.active is not None
        expected = dict(tool_results or {})
        events: list[dict[str, Any]] = []
        if expected:
            pending_completion = set(expected)
            async with asyncio.timeout(10):
                while expected or pending_completion:
                    event = await session.rpc.events.get()
                    events.append(event)
                    if event.get("method") == "item/tool/call":
                        params = event["params"]
                        result = expected.pop(params["callId"])
                        if (
                            params["tool"] != result["name"]
                            or params["arguments"] != result["arguments"]
                        ):
                            raise ValueError("native tool callback differs from recorded call")
                        await session.rpc.send(
                            {
                                "id": event["id"],
                                "result": {
                                    "contentItems": [
                                        {"type": "inputText", "text": json.dumps(result["output"])}
                                    ],
                                    "success": True,
                                },
                            }
                        )
                    if event.get("method") == "item/completed":
                        item = event.get("params", {}).get("item", {})
                        if item.get("id") in pending_completion:
                            if item.get("status") != "completed" or not item.get("success"):
                                raise ValueError("native tool result did not complete successfully")
                            pending_completion.remove(item["id"])
            # Do not interrupt: native tool persistence can lag item/completed.
            # The proxy rejects the automatic next response request locally; wait for
            # native turn completion with the accepted tool result intact in history.
        async with asyncio.timeout(30):
            while True:
                event = await session.rpc.events.get()
                events.append(event)
                if event.get("method") == "turn/completed":
                    break
        session.events.extend(events)
        self.windows[-1]["native_events"] = events
        self.windows[-1]["tool_results"] = tool_results or {}
        atomic_json(
            self.active / "events.json", {"events": events, "tool_results": tool_results or {}}
        )
        self.active = None
