"""Bounded Responses transport recorder for subscription-capable harnesses.

This is a recording proxy, not a credential client. The supported harness supplies
authentication; credentials are forwarded only to the operator-pinned upstream and
never written to artifacts. A task-independent tool allowlist and one-request budget
are applied before forwarding. Existing Anthropic proxy behavior is unchanged.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web

from nsr_study.experiments.contracts import canonical, digest
from nsr_study.experiments.records import atomic_json
from nsr_study.irr.proxy.record import ProxyRecordWriter, RecordWriteError, encode_bytes


class SSE:
    def __init__(self) -> None:
        self.buffer = b""

    def feed(self, data: bytes) -> list[dict[str, Any]]:
        self.buffer += data
        normalized = self.buffer.replace(b"\r\n", b"\n")
        blocks = normalized.split(b"\n\n")
        self.buffer = blocks.pop()
        events: list[dict[str, Any]] = []
        for block in blocks:
            payload = b"\n".join(
                line[5:].lstrip() for line in block.splitlines() if line.startswith(b"data:")
            )
            if not payload or payload == b"[DONE]":
                continue
            value = json.loads(payload)
            if not isinstance(value, dict):
                raise ValueError("nonobject streaming event")
            events.append(value)
        return events


def restrict_tools(
    request: dict[str, Any], allowed: list[str], tool_contracts: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    """Keep declared task tools in declared order; no hidden built-in capabilities."""

    def select(candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        available = {}
        for tool in candidates:
            if tool.get("type") == "function" and tool.get("name") in allowed:
                if tool["name"] in available:
                    raise ValueError("duplicate allowed tool")
                available[tool["name"]] = tool
        if set(available) != set(allowed) or len(allowed) != len(set(allowed)):
            raise ValueError("declared task tools missing or duplicated")
        if tool_contracts is not None:
            if [tool["name"] for tool in tool_contracts] != allowed:
                raise ValueError("tool contracts differ from allowlist")
            # The native harness normalizes schemas and drops bounds. The effective
            # model request must contain exactly the allocated definitions. Preserve
            # original_request.json independently; reconciliation checks this output.
            for tool in tool_contracts:
                available[tool["name"]] = {
                    **available[tool["name"]],
                    "description": tool["description"],
                    "parameters": tool["inputSchema"],
                }
        return [available[name] for name in allowed]

    if not allowed:
        if tool_contracts not in (None, []):
            raise ValueError("empty allowlist has nonempty contracts")
        return {
            **request,
            "input": [item for item in request.get("input", []) if "tools" not in item],
            "tools": [],
            "parallel_tool_calls": False,
        }

    if "tools" in request:
        return {**request, "tools": select(request["tools"]), "parallel_tool_calls": False}
    # Responses Lite puts the authoritative tool definitions in a developer input item.
    frames = [item for item in request.get("input", []) if "tools" in item]
    if len(frames) != 1:
        raise ValueError("expected exactly one inline tool definition frame")
    namespaces = [tool for tool in frames[0]["tools"] if tool.get("name") == "functions"]
    if len(namespaces) != 1 or namespaces[0].get("type") != "namespace":
        raise ValueError("unexpected inline task namespace")
    frame = {**frames[0], "tools": [{**namespaces[0], "tools": select(namespaces[0]["tools"])}]}
    return {
        **request,
        "input": [frame if item is frames[0] else item for item in request["input"]],
        "parallel_tool_calls": False,
    }


def harness_events(
    response: dict[str, Any], allowed: list[str], tool_contracts: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """Buffer the complete response; unsafe/ambiguous calls never reach built-in handlers.

    The original exchange is preserved independently. Native records receive final
    items only; quarantined calls remain in the independent record, not as executed calls.
    """
    from nsr_study.experiments.contracts import select_call
    from nsr_study.experiments.evaluation import decode_response

    decoded = decode_response(response)
    contracts = tool_contracts if tool_contracts is not None else [{"name": n} for n in allowed]
    if [tool["name"] for tool in contracts] != allowed:
        raise ValueError("tool contracts differ from allowlist")
    valid = select_call(decoded, contracts, 120) is not None
    output = response.get("output", [])
    if not valid:
        output = [item for item in output if not item.get("type", "").endswith("_call")]
    final = {key: value for key, value in response.items() if key != "elapsed_s"}
    final["output"] = output
    events: list[dict[str, Any]] = [
        {"type": "response.created", "response": {**final, "output": [], "status": "in_progress"}}
    ]
    for index, item in enumerate(output):
        events.extend(
            [
                {"type": "response.output_item.added", "output_index": index, "item": item},
                {"type": "response.output_item.done", "output_index": index, "item": item},
            ]
        )
    events.append({"type": "response.completed", "response": final})
    return events


class ResponseProxy:
    def __init__(
        self,
        directory: Path,
        upstream: str,
        tools: list[str],
        *,
        local_test: bool = False,
        tool_contracts: list[dict[str, Any]] | None = None,
        request_timeout_s: float = 125,
    ) -> None:
        if not 0 < request_timeout_s <= 3605:
            raise ValueError("request timeout must be positive and at most 3605 seconds")
        parsed = urlsplit(upstream)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("upstream must be an origin/path without credentials or query")
        if local_test:
            if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost"):
                raise ValueError("fixture upstream must be loopback")
        elif parsed.scheme != "https" or parsed.hostname != "chatgpt.com":
            raise ValueError("subscription upstream must be the pinned ChatGPT HTTPS service")
        self.directory = directory
        self.upstream = upstream.rstrip("/")
        self.tools = tools
        self.tool_contracts = tool_contracts
        self.local_test = local_test
        self.request_timeout_s = request_timeout_s
        self.writer = ProxyRecordWriter(directory / "proxy.jsonl")
        self.ready = asyncio.Event()
        self.response: dict[str, Any] | None = None
        self.failure: str | None = None
        self.inference_requests = 0
        self.started: int | None = None
        self.runner: web.AppRunner | None = None
        self.session: aiohttp.ClientSession | None = None

    async def start(self, host: str, port: int = 0, *, socket: Path | None = None) -> int:
        app = web.Application(client_max_size=8 * 1024 * 1024)
        app.router.add_route("*", "/{path:.*}", self.handle)
        self.runner = web.AppRunner(app, access_log=None)
        await self.runner.setup()
        site = (
            web.UnixSite(self.runner, str(socket))
            if socket
            else web.TCPSite(self.runner, host, port)
        )
        await site.start()
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=self.request_timeout_s), trust_env=False
        )
        return 0 if socket else int(self.runner.addresses[0][1])

    def arm(self) -> None:
        if self.started is not None:
            raise ValueError("proxy already armed")
        self.started = time.monotonic_ns()

    async def handle(self, request: web.Request) -> web.StreamResponse:
        if (
            request.method != "POST"
            or request.path not in ("/responses", "/v1/responses")
            or request.query_string
        ):
            self.writer.write(
                "request_refused",
                {"reason": "endpoint_not_allowed", "method": request.method, "path": request.path},
            )
            return web.json_response({"error": "endpoint_not_allowed"}, status=403)
        if self.started is None or self.inference_requests:
            self.writer.write("request_refused", {"reason": "response_window_closed"})
            return web.json_response({"error": "response_window_closed"}, status=409)
        if request.headers.get("Content-Encoding", "identity") != "identity":
            self.failure = "unexpected_request_encoding"
            self.ready.set()
            return web.json_response({"error": self.failure}, status=400)
        # The budget is consumed before any upstream I/O, including failed requests.
        self.inference_requests += 1
        downstream: web.StreamResponse | None = None
        try:
            original = await request.json()
            if not isinstance(original, dict):
                raise ValueError("request must be an object")
            headers = {
                k: v
                for k, v in request.headers.items()
                if k.lower()
                not in {
                    "host",
                    "content-length",
                    "connection",
                    "accept-encoding",
                    "content-encoding",
                }
            }
            headers["Content-Type"] = "application/json"
            headers["Accept-Encoding"] = "identity"
            authorization = request.headers.get("Authorization", "")
            self.writer.add_secrets(
                [
                    authorization,
                    authorization.removeprefix("Bearer "),
                    request.headers.get("ChatGPT-Account-Id", ""),
                ]
            )
            atomic_json(
                self.directory / "original_request.json",
                json.loads(self.writer.redact_text(canonical(original).decode())),
            )
            outgoing = restrict_tools(original, self.tools, self.tool_contracts)
            outgoing["stream"] = True
            body = canonical(outgoing)
            if not self.local_test and (
                not authorization.startswith("Bearer ")
                or any(k.lower() == "x-api-key" for k in headers)
            ):
                raise ValueError("subscription bearer authentication required")
            # No request/response header values are stored. Synthetic content only.
            self.writer.write(
                "request",
                {
                    "exchange_id": "primary_1",
                    "body": encode_bytes(body),
                    "original_body_sha256": digest(original),
                    "offered_tools": self.tools,
                    "auth_kind": "fixture" if self.local_test else "harness_bearer",
                },
            )
            atomic_json(
                self.directory / "forwarded_request.json",
                json.loads(self.writer.redact_text(canonical(outgoing).decode())),
            )
            assert self.session is not None
            async with self.session.post(
                self.upstream + "/responses", data=body, headers=headers, allow_redirects=False
            ) as upstream:
                self.writer.write(
                    "response_start", {"exchange_id": "primary_1", "status": upstream.status}
                )
                downstream = web.StreamResponse(
                    status=upstream.status,
                    headers={
                        "Content-Type": upstream.headers.get("Content-Type", "text/event-stream")
                    },
                )
                await downstream.prepare(request)
                parser = SSE()
                completed: dict[str, Any] | None = None
                completed_elapsed: float | None = None
                async for chunk in upstream.content.iter_any():
                    self.writer.write(
                        "response_chunk", {"exchange_id": "primary_1", "body": encode_bytes(chunk)}
                    )
                    if upstream.status == 200:
                        for event in parser.feed(chunk):
                            if event.get("type") == "response.completed":
                                if completed is not None:
                                    raise ValueError("multiple response completions")
                                completed = dict(event["response"])
                                completed_elapsed = (time.monotonic_ns() - self.started) / 1e9
                    if completed is not None:
                        break
                elapsed = (
                    completed_elapsed
                    if completed_elapsed is not None
                    else (time.monotonic_ns() - self.started) / 1e9
                )
                self.writer.write(
                    "exchange_end",
                    {
                        "exchange_id": "primary_1",
                        "status": upstream.status,
                        "completion_status": "complete" if completed is not None else "interrupted",
                        "elapsed_s": elapsed,
                    },
                )
                if completed is not None:
                    self.response = {**completed, "elapsed_s": elapsed}
                    atomic_json(
                        self.directory / "response_timing.json",
                        {
                            "dispatch_monotonic_ns": self.started,
                            "completion_monotonic_ns": self.started + round(elapsed * 1e9),
                        },
                    )
                    atomic_json(
                        self.directory / "response.json",
                        json.loads(self.writer.redact_text(canonical(self.response).decode())),
                    )
                else:
                    self.failure = f"upstream_incomplete_{upstream.status}"
                if self.response is not None:
                    events = harness_events(self.response, self.tools, self.tool_contracts)
                    atomic_json(self.directory / "forwarded_events.json", {"events": events})
                    for event in events:
                        await downstream.write(b"data: " + canonical(event) + b"\n\n")
                self.ready.set()
                await downstream.write_eof()
                return downstream
        except (TimeoutError, ValueError, OSError, aiohttp.ClientError, RecordWriteError) as exc:
            # Store only a controlled exception class: never credential-bearing repr.
            self.failure = f"collector_{type(exc).__name__}"
            if not self.writer.failed:
                self.writer.write("collector_failure", {"reason": self.failure})
            self.ready.set()
            if downstream is not None:
                downstream.force_close()
                return downstream
            return web.json_response({"error": self.failure}, status=502)

    async def close(self) -> None:
        if self.runner is not None:
            await self.runner.cleanup()
        if self.session is not None:
            await self.session.close()
        self.writer.close()
