from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import aiohttp
import pytest
from aiohttp import web

from nsr_study.experiments.transport import SSE, ResponseProxy, restrict_tools


def test_stream_boundaries() -> None:
    event = {"type": "response.completed", "response": {"status": "completed"}}
    wire = b"data: " + json.dumps(event).encode() + b"\r\n\r\n"
    for split in range(len(wire) + 1):
        parser = SSE()
        assert parser.feed(wire[:split]) + parser.feed(wire[split:]) == [event]
    parser = SSE()
    assert parser.feed(b'data: {"partial":1}') == []


def test_effective_tools_not_configuration() -> None:
    body = {
        "tools": [
            {"type": "function", "name": "shell"},
            {"type": "function", "name": "b"},
            {"type": "function", "name": "a"},
            {"type": "web_search"},
        ]
    }
    effective = restrict_tools(body, ["a", "b"])
    assert [t["name"] for t in effective["tools"]] == ["a", "b"]
    assert effective["parallel_tool_calls"] is False
    assert len(body["tools"]) == 4
    with pytest.raises(ValueError):
        restrict_tools(body, ["missing"])
    with pytest.raises(ValueError):
        restrict_tools(body, ["a", "a"])


def test_recording_budget_and_redaction(tmp_path: Path) -> None:
    async def scenario() -> None:
        calls: list[dict[str, Any]] = []

        async def upstream(request: web.Request) -> web.StreamResponse:
            calls.append(await request.json())
            assert request.headers["Authorization"] == "Bearer synthetic-test-credential"
            result = {
                "type": "response.completed",
                "response": {
                    "status": "completed",
                    "model": "fixture-model",
                    "output": [
                        {"type": "function_call", "name": "a", "arguments": "{}", "call_id": "c"}
                    ],
                },
            }
            response = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
            await response.prepare(request)
            await response.write(b"data: " + json.dumps(result).encode() + b"\n\n")
            await response.write_eof()
            return response

        app = web.Application()
        app.router.add_post("/responses", upstream)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        upstream_port = runner.addresses[0][1]
        proxy = ResponseProxy(
            tmp_path, f"http://127.0.0.1:{upstream_port}", ["a", "b"], local_test=True
        )
        port = await proxy.start("127.0.0.1")
        body = {
            "model": "fixture-model",
            "tools": [{"type": "function", "name": n} for n in ["shell", "b", "a"]],
        }
        try:
            async with aiohttp.ClientSession() as client:
                async with client.post(f"http://127.0.0.1:{port}/responses", json=body) as rejected:
                    assert rejected.status == 409
                assert not calls
                proxy.arm()
                async with client.post(
                    f"http://127.0.0.1:{port}/responses",
                    json=body,
                    headers={"authorization": "Bearer synthetic-test-credential"},
                ) as response:
                    assert response.status == 200
                    await response.read()
                assert proxy.ready.is_set()
                assert proxy.response is not None
                assert proxy.response["output"][0]["call_id"] == "c"
                assert [t["name"] for t in calls[0]["tools"]] == ["a", "b"]
                async with client.post(f"http://127.0.0.1:{port}/responses", json=body) as second:
                    assert second.status == 409
                assert len(calls) == 1
            for path in tmp_path.iterdir():
                assert b"synthetic-test-credential" not in path.read_bytes()
            assert len((tmp_path / "proxy.jsonl").read_text().splitlines()) >= 6
        finally:
            await proxy.close()
            await runner.cleanup()

    asyncio.run(scenario())


def test_no_arbitrary_upstream(tmp_path: Path) -> None:
    for url in [
        "https://example.invalid",
        "http://chatgpt.com",
        "https://chatgpt.com@evil.invalid",
        "https://chatgpt.com/?token=x",
    ]:
        with pytest.raises(ValueError):
            ResponseProxy(tmp_path, url, ["a", "b"])


def test_incomplete_stream_never_reaches_native_tools(tmp_path: Path) -> None:
    async def scenario() -> None:
        async def upstream(request: web.Request) -> web.Response:
            item = {
                "type": "response.output_item.done",
                "output_index": 0,
                "item": {
                    "type": "function_call",
                    "call_id": "partial",
                    "name": "a",
                    "arguments": "{}",
                },
            }
            return web.Response(
                body=b"data: " + json.dumps(item).encode() + b"\n\n",
                content_type="text/event-stream",
            )

        app = web.Application()
        app.router.add_post("/responses", upstream)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        proxy = ResponseProxy(
            tmp_path, f"http://127.0.0.1:{runner.addresses[0][1]}", ["a"], local_test=True
        )
        port = await proxy.start("127.0.0.1")
        proxy.arm()
        try:
            async with aiohttp.ClientSession() as client:
                async with client.post(
                    f"http://127.0.0.1:{port}/responses",
                    json={"tools": [{"type": "function", "name": "a"}]},
                ) as response:
                    assert await response.read() == b""
            assert proxy.ready.is_set() and proxy.response is None
            assert proxy.failure == "upstream_incomplete_200"
            assert not (tmp_path / "response.json").exists()
            assert not (tmp_path / "forwarded_events.json").exists()
            assert "partial" in (tmp_path / "proxy.jsonl").read_text()
        finally:
            await proxy.close()
            await runner.cleanup()

    asyncio.run(scenario())


def test_dynamic_credential_redaction(tmp_path: Path) -> None:
    from nsr_study.irr.proxy.record import ProxyRecordWriter

    writer = ProxyRecordWriter(tmp_path / "record.jsonl", ["synthetic-old-secret"])
    writer.add_secrets(["synthetic-new-secret", ""])
    writer.write("test", {"text": "synthetic-old-secret synthetic-new-secret"})
    writer.close()
    text = (tmp_path / "record.jsonl").read_text()
    assert "synthetic-old-secret" not in text and "synthetic-new-secret" not in text
    assert text.count("[redacted:upstream_key]") == 2


def test_dns_transport_interface_without_public_subclass(tmp_path: Path) -> None:
    from nsr_study.irr.dnslog.server import QueryRecorder, _Udp
    from nsr_study.irr.proxy.record import ProxyRecordWriter

    class Datagram(asyncio.BaseTransport):
        def __init__(self) -> None:
            self.sent: list[bytes] = []

        def sendto(self, data: bytes, addr: Any) -> None:
            self.sent.append(data)

    writer = ProxyRecordWriter(tmp_path / "dns.jsonl")
    transport = Datagram()
    receiver = _Udp(QueryRecorder(writer))
    receiver.connection_made(transport)
    query = bytes.fromhex("4e5301000001000000000000") + b"\x04test\x07invalid\x00\x00\x01\x00\x01"
    receiver.datagram_received(query, ("127.0.0.1", 4000))
    assert len(transport.sent) == 1 and transport.sent[0][3] & 15 == 3
    writer.close()


@pytest.mark.parametrize("timeout_s", [0.01, 1.0])
def test_configured_timeout_controls_actual_upstream_request(
    tmp_path: Path, timeout_s: float
) -> None:
    async def scenario() -> None:
        async def upstream(request: web.Request) -> web.Response:
            await asyncio.sleep(0.1)
            value = {
                "type": "response.completed",
                "response": {"status": "completed", "model": "fixture", "output": []},
            }
            return web.Response(
                body=b"data: " + json.dumps(value).encode() + b"\n\n",
                content_type="text/event-stream",
            )

        app = web.Application()
        app.router.add_post("/responses", upstream)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        proxy = ResponseProxy(
            tmp_path,
            f"http://127.0.0.1:{runner.addresses[0][1]}",
            [],
            local_test=True,
            request_timeout_s=timeout_s,
        )
        port = await proxy.start("127.0.0.1")
        proxy.arm()
        try:
            async with aiohttp.ClientSession() as client:
                async with client.post(
                    f"http://127.0.0.1:{port}/responses", json={"tools": []}
                ) as response:
                    await response.read()
            assert proxy.ready.is_set()
            assert (proxy.response is not None) is (timeout_s == 1.0)
            if timeout_s < 0.1:
                assert proxy.failure == "collector_TimeoutError"
        finally:
            await proxy.close()
            await runner.cleanup()

    asyncio.run(scenario())
