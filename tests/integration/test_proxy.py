"""Model-exchange proxy (ROADMAP V2) against a local mock upstream. No live API calls.

Fixtures in fixtures/proxy/ are hand-written in the Anthropic Messages API format with
fictional content; they are not captures of real traffic.
"""

from __future__ import annotations

import asyncio
import base64
import errno
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from nsr_study.irr.proxy import ProxyConfig, ProxyRecordWriter, RecordWriteError, create_app
from nsr_study.irr.proxy.record import REDACTED_SECRET

FIXTURES = Path(__file__).parent / "fixtures" / "proxy"
REQUEST_BODY = (FIXTURES / "messages_request.json").read_bytes()
RESPONSE_BODY = (FIXTURES / "messages_response.json").read_bytes()
STREAM_BODY = (FIXTURES / "messages_stream.sse").read_bytes()
STREAM_EVENTS = [e + b"\n\n" for e in STREAM_BODY.split(b"\n\n") if e]

# Obviously fictional credentials.
REAL_KEY = "sk-ant-test-REAL-0000-example-invalid"
DUMMY_KEY = "sk-ant-test-DUMMY-container-key"

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


# --------------------------------------------------------------------------- helpers


@dataclass
class Upstream:
    """Mock upstream: records what it received."""

    requests: list[dict[str, Any]] = field(default_factory=list)

    async def _note(self, request: web.Request) -> bytes:
        body = await request.read()
        self.requests.append(
            {
                "method": request.method,
                "path_qs": request.path_qs,
                "headers": list(request.headers.items()),
                "body": body,
            }
        )
        return body

    async def messages(self, request: web.Request) -> web.StreamResponse:
        body = await self._note(request)
        if json.loads(body).get("stream"):
            return await self._stream(request, STREAM_BODY)
        return web.Response(
            body=RESPONSE_BODY,
            content_type="application/json",
            headers={"request-id": "req_test_0001", "anthropic-organization-id": "org-test"},
        )

    async def _stream(self, request: web.Request, payload: bytes) -> web.StreamResponse:
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream; charset=utf-8"})
        await resp.prepare(request)
        # Odd-sized writes, so event boundaries fall inside network reads.
        for i in range(0, len(payload), 37):
            await resp.write(payload[i : i + 37])
            await asyncio.sleep(0.001)
        await resp.write_eof()
        return resp

    async def interrupted(self, request: web.Request) -> web.StreamResponse:
        await self._note(request)
        cut = len(b"".join(STREAM_EVENTS[:3])) + 20  # three events and part of a fourth
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream"})
        await resp.prepare(request)
        await resp.write(STREAM_BODY[:cut])
        await asyncio.sleep(0.05)  # let the bytes leave before the connection drops
        assert request.transport is not None
        request.transport.close()
        return resp

    async def echo_key(self, request: web.Request) -> web.StreamResponse:
        await self._note(request)
        key = request.headers.get("x-api-key", "")
        return web.json_response({"type": "error", "echo": key}, status=401)

    def app(self) -> web.Application:
        app = web.Application()
        app.router.add_post("/v1/messages", self.messages)
        app.router.add_post("/v1/interrupted", self.interrupted)
        app.router.add_post("/v1/echo", self.echo_key)
        return app


class FailingWriter(ProxyRecordWriter):
    """Raises ENOSPC on the n-th record of a given type, like a full disk."""

    def __init__(self, path: Path, fail_on: str, occurrence: int = 1) -> None:
        super().__init__(path, secrets=[REAL_KEY])
        self.fail_on = fail_on
        self.occurrence = occurrence
        self.seen = 0

    def _append(self, data: bytes) -> None:
        if json.loads(data)["record_type"] == self.fail_on:
            self.seen += 1
            if self.seen == self.occurrence:
                raise OSError(errno.ENOSPC, "No space left on device")
        super()._append(data)


@dataclass
class Harness:
    upstream: Upstream
    proxy_url: str
    client: aiohttp.ClientSession
    log_path: Path

    def records(self) -> list[dict[str, Any]]:
        lines = self.log_path.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def exchange(self, record_type: str) -> list[dict[str, Any]]:
        return [r for r in self.records() if r["record_type"] == record_type]

    def post(self, path: str, body: bytes, **headers: str) -> Any:
        hdrs = {"x-api-key": DUMMY_KEY, "content-type": "application/json", **headers}
        return self.client.post(self.proxy_url + path, data=body, headers=hdrs)


@asynccontextmanager
async def running(
    tmp_path: Path, writer: ProxyRecordWriter | None = None
) -> AsyncIterator[Harness]:
    log_path = tmp_path / "proxy_record.jsonl"
    upstream = Upstream()
    async with TestServer(upstream.app()) as up_server:
        config = ProxyConfig(
            upstream_base_url=str(up_server.make_url("")),
            upstream_api_key=REAL_KEY,
            read_timeout_s=5.0,
        )
        if writer is None:
            writer = ProxyRecordWriter(log_path, secrets=[REAL_KEY])
        async with TestServer(create_app(config, writer)) as proxy_server:
            async with aiohttp.ClientSession() as client:
                yield Harness(upstream, str(proxy_server.make_url("")), client, writer.path)


def decode(payload: dict[str, Any]) -> bytes:
    if payload["encoding"] == "utf8":
        return str(payload["data"]).encode("utf-8")
    return base64.b64decode(payload["data"])


async def read_until_error(resp: aiohttp.ClientResponse) -> tuple[bytes, bool]:
    """Bytes received before the stream ended, and whether it ended in an error."""
    got = bytearray()
    try:
        while chunk := await resp.content.readany():
            got.extend(chunk)
    except aiohttp.ClientPayloadError:
        return bytes(got), True
    return bytes(got), False


def stream_request() -> bytes:
    body = json.loads(REQUEST_BODY)
    body["stream"] = True
    return json.dumps(body).encode()


# --------------------------------------------------------------------------- tests


def test_non_streaming_exchange_is_recorded_and_forwarded(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with running(tmp_path) as h:
            async with h.post("/v1/messages?beta=true", REQUEST_BODY) as resp:
                assert resp.status == 200
                assert await resp.read() == RESPONSE_BODY
                assert resp.headers["request-id"] == "req_test_0001"

            assert h.upstream.requests[0]["path_qs"] == "/v1/messages?beta=true"
            assert h.upstream.requests[0]["body"] == REQUEST_BODY

            types = [r["record_type"] for r in h.records()]
            assert types == [
                "proxy_start",
                "request",
                "response_start",
                "response_body",
                "exchange_end",
            ]
            records = h.records()
            assert [r["seq"] for r in records] == list(range(len(records)))
            ids = {r["exchange_id"] for r in records[1:]}
            assert len(ids) == 1

            req = h.exchange("request")[0]
            assert req["method"] == "POST"
            assert req["path"] == "/v1/messages?beta=true"
            assert decode(req["body"]) == REQUEST_BODY
            assert req["body"]["bytes"] == len(REQUEST_BODY)

            start = h.exchange("response_start")[0]
            assert start["status"] == 200
            assert ["request-id", "req_test_0001"] in start["headers"]

            assert decode(h.exchange("response_body")[0]["body"]) == RESPONSE_BODY

            end = h.exchange("exchange_end")[0]
            assert end["completion_status"] == "complete"
            assert end["interruption_reason"] is None
            assert end["body_bytes_forwarded"] == len(RESPONSE_BODY)

    asyncio.run(scenario())


def test_streaming_exchange_records_each_event_before_forwarding(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with running(tmp_path) as h:
            async with h.post("/v1/messages", stream_request()) as resp:
                assert resp.status == 200
                assert resp.headers["Content-Type"].startswith("text/event-stream")
                received, errored = await read_until_error(resp)
            assert not errored
            assert received == STREAM_BODY

            chunks = h.exchange("response_chunk")
            assert [decode(c["data"]) for c in chunks] == STREAM_EVENTS
            assert [c["chunk_index"] for c in chunks] == list(range(len(STREAM_EVENTS)))
            assert not any(c["partial"] for c in chunks)
            stamps = [c["monotonic_ns"] for c in chunks]
            assert stamps == sorted(stamps)
            assert all(c["ts"].endswith("+00:00") for c in chunks)

            end = h.exchange("exchange_end")[0]
            assert end["completion_status"] == "complete"
            assert end["chunk_count"] == len(STREAM_EVENTS)
            assert end["body_bytes_forwarded"] == len(STREAM_BODY)

    asyncio.run(scenario())


def test_interrupted_stream_is_recorded_as_interrupted(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with running(tmp_path) as h:
            async with h.post("/v1/interrupted", stream_request()) as resp:
                assert resp.status == 200
                received, errored = await read_until_error(resp)
            # The harness sees an incomplete response, not a clean end of stream.
            assert errored

            chunks = h.exchange("response_chunk")
            logged = b"".join(decode(c["data"]) for c in chunks)
            assert logged == STREAM_BODY[: len(logged)]
            assert [decode(c["data"]) for c in chunks[:3]] == STREAM_EVENTS[:3]
            assert len(chunks) == 4 and chunks[3]["partial"] is True
            assert received == logged

            end = h.exchange("exchange_end")[0]
            assert end["completion_status"] == "interrupted"
            assert end["interruption_reason"] == "upstream_disconnected"

    asyncio.run(scenario())


def test_key_is_substituted_and_never_recorded(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with running(tmp_path) as h:
            extra = {"authorization": f"Bearer {DUMMY_KEY}"}
            async with h.post("/v1/messages", REQUEST_BODY, **extra) as resp:
                assert resp.status == 200

            sent = h.upstream.requests[0]["headers"]
            api_keys = [v for k, v in sent if k.lower() == "x-api-key"]
            assert api_keys == [REAL_KEY]
            assert not [k for k, _ in sent if k.lower() == "authorization"]
            assert DUMMY_KEY not in json.dumps(sent)

            text = h.log_path.read_text(encoding="utf-8")
            assert REAL_KEY not in text
            assert DUMMY_KEY not in text
            req = h.exchange("request")[0]
            redacted = {k.lower(): v for k, v in req["headers"]}
            assert redacted["x-api-key"] == "[redacted]"
            assert redacted["authorization"] == "[redacted]"
            upstream_hdrs = {k.lower(): v for k, v in req["upstream_headers"]}
            assert upstream_hdrs["x-api-key"] == "[redacted]"
            assert upstream_hdrs["accept-encoding"] == "identity"

    asyncio.run(scenario())


def test_key_echoed_by_upstream_is_redacted_in_record(tmp_path: Path) -> None:
    async def scenario() -> None:
        async with running(tmp_path) as h:
            async with h.post("/v1/echo", REQUEST_BODY) as resp:
                assert resp.status == 401
                await resp.read()
            text = h.log_path.read_text(encoding="utf-8")
            assert REAL_KEY not in text
            body = json.loads(decode(h.exchange("response_body")[0]["body"]))
            assert body["echo"] == REDACTED_SECRET

    asyncio.run(scenario())


def test_request_record_failure_blocks_forwarding_and_latches(tmp_path: Path) -> None:
    writer = FailingWriter(tmp_path / "proxy_record.jsonl", fail_on="request")

    async def scenario() -> None:
        async with running(tmp_path, writer) as h:
            for _ in range(2):  # the second request is refused because the writer latched
                async with h.post("/v1/messages", REQUEST_BODY) as resp:
                    assert resp.status == 503
                    assert resp.headers["x-nsr-proxy-error"] == "record_write_failed"
                    await resp.read()
            assert h.upstream.requests == []
            assert writer.failed

    asyncio.run(scenario())


def test_latched_writer_appends_a_record_write_failed_marker(tmp_path: Path) -> None:
    writer = FailingWriter(tmp_path / "proxy_record.jsonl", fail_on="request")

    async def scenario() -> None:
        async with running(tmp_path, writer) as h:
            async with h.post("/v1/messages", REQUEST_BODY) as resp:
                assert resp.status == 503
                await resp.read()
            markers = h.exchange("record_write_failed")
            assert len(markers) == 1
            assert markers[0]["failed_record_type"] == "request"
            assert "No space left" in markers[0]["reason"]

    asyncio.run(scenario())


@pytest.mark.parametrize("fail_on", ["response_start", "response_body"])
def test_response_record_failure_returns_error_not_upstream_bytes(
    tmp_path: Path, fail_on: str
) -> None:
    writer = FailingWriter(tmp_path / "proxy_record.jsonl", fail_on=fail_on)

    async def scenario() -> None:
        async with running(tmp_path, writer) as h:
            async with h.post("/v1/messages", REQUEST_BODY) as resp:
                assert resp.status == 503
                body = await resp.read()
            assert RESPONSE_BODY not in body
            assert "request-id" not in resp.headers

    asyncio.run(scenario())


def test_chunk_record_failure_stops_stream_at_last_recorded_byte(tmp_path: Path) -> None:
    writer = FailingWriter(tmp_path / "proxy_record.jsonl", fail_on="response_chunk", occurrence=4)

    async def scenario() -> None:
        async with running(tmp_path, writer) as h:
            async with h.post("/v1/messages", stream_request()) as resp:
                assert resp.status == 200
                received, errored = await read_until_error(resp)
            assert errored
            chunks = h.exchange("response_chunk")
            assert len(chunks) == 3
            # Nothing reached the harness that is not in the record.
            assert received == b"".join(decode(c["data"]) for c in chunks)
            assert h.exchange("exchange_end") == []

            async with h.post("/v1/messages", REQUEST_BODY) as resp:
                assert resp.status == 503
                await resp.read()
            assert len(h.upstream.requests) == 1

    asyncio.run(scenario())


def test_writer_on_full_device_fails_and_latches() -> None:
    dev_full = Path("/dev/full")
    if not dev_full.exists():
        pytest.skip("/dev/full not available")
    writer = ProxyRecordWriter(dev_full)
    with pytest.raises(RecordWriteError):
        writer.write("proxy_start", {})
    assert writer.failed
    with pytest.raises(RecordWriteError):
        writer.write("proxy_start", {})
    writer.close()


def test_config_repr_hides_key() -> None:
    config = ProxyConfig(
        upstream_base_url="https://upstream.example.invalid", upstream_api_key=REAL_KEY
    )
    assert REAL_KEY not in repr(config)
    with pytest.raises(ValueError):
        ProxyConfig(upstream_base_url="https://upstream.example.invalid", upstream_api_key="")
