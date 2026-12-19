"""Model-exchange proxy: a logging reverse proxy for the Anthropic API (ROADMAP V2).

Harnesses reach the proxy over plain HTTP (``ANTHROPIC_BASE_URL`` for Claude Code, the
provider ``baseURL`` for OpenCode). The proxy forwards to the upstream API over TLS.

Per exchange it writes, in order, each record fsynced before the bytes it describes are
forwarded (see :mod:`nsr_study.irr.proxy.record`):

1. ``request``        before the request is sent upstream;
2. ``response_start`` before the response status and headers are sent to the harness;
3. ``response_chunk`` (one per SSE event) or ``response_body`` (non-streaming), each
   before those bytes are sent to the harness;
4. ``exchange_end``   with ``completion_status`` ``complete`` or ``interrupted``. For a
   complete exchange it is written before the end of the response is signalled.

Credentials: the incoming ``x-api-key`` / ``authorization`` headers (the container's
dummy key) are removed and the real key, held only in the proxy's environment, is
injected as ``x-api-key``. Credential header values are redacted in the record, and the
writer also replaces any occurrence of the real key anywhere in a serialized record.

Fail closed: once a record write fails, the exchange in progress stops (an error status
if the response has not started, otherwise the connection to the harness is closed
without completing the response) and every later request is refused without being
forwarded.

Request targets (SEC-3): only origin-form targets (starting with ``/``) are forwarded.
Absolute-form, authority-form and asterisk-form targets, and any target whose upstream
URL would not have the configured upstream host and port, get a 400 with an
Anthropic-shaped error body and one ``request_refused`` record; nothing is sent upstream
and the key is not used. The upstream URL is built with ``URL.build`` from the configured
base's components and the target's path and query, never by joining strings, and the
host is checked before every forward. ``request_refused`` carries a ``refusal_id``, not an
``exchange_id``, so readers of exchanges skip it. Request targets the HTTP parser itself
rejects (aiohttp answers 400) never reach the proxy and are not recorded.

Slice limitations (close before confirmatory runs; see ROADMAP §3):
- one fsync per record, done synchronously on the event loop; this serializes all
  concurrent exchanges on disk I/O, which is accepted for the pilot;
- SSE events are split on blank lines (``\\n\\n`` or ``\\r\\n\\r\\n``) only; splitting
  only affects record granularity, since the concatenated chunks are byte-exact;
- no per-episode credential check or rate-limit quota (design spine §2.6, §3.1).
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from typing import Any

import aiohttp
from aiohttp import web
from aiohttp.typedefs import Handler
from multidict import CIMultiDict
from yarl import URL

from nsr_study.irr.proxy.record import ProxyRecordWriter, RecordWriteError, encode_bytes

log = logging.getLogger("nsr_study.irr.proxy")

# 1: slice (V2). 2: adds the ``request_refused`` record type (SEC-3); every v1 record type
# is unchanged, so a v1 record is also a valid v2 record.
PROXY_RECORD_FORMAT_VERSION = 2

REDACTED = "[redacted]"

# Request headers carrying a credential. Removed before forwarding; redacted in records.
CREDENTIAL_HEADERS = frozenset({"x-api-key", "authorization", "proxy-authorization"})

HOP_BY_HOP_HEADERS = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "proxy-connection",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    }
)

# Not copied to the upstream request. The HTTP client sets Host and Content-Length;
# Accept-Encoding is forced to identity so the recorded bytes are uncompressed.
REQUEST_HEADERS_NOT_FORWARDED = (
    HOP_BY_HOP_HEADERS
    | CREDENTIAL_HEADERS
    | {
        "host",
        "content-length",
        "accept-encoding",
    }
)

# Not copied to the harness response. Framing is redone by the proxy's server.
RESPONSE_HEADERS_NOT_FORWARDED = HOP_BY_HOP_HEADERS | {"content-length"}

# Headers the HTTP client would otherwise add on its own; skipped so upstream receives
# only what the harness sent (plus Host, Content-Length, the key, Accept-Encoding).
CLIENT_AUTO_HEADERS_SKIPPED = ("User-Agent", "Accept", "Content-Type")

SSE_EVENT_BOUNDARIES = (b"\r\n\r\n", b"\n\n")


@dataclass(frozen=True)
class ProxyConfig:
    upstream_base_url: str
    upstream_api_key: str
    connect_timeout_s: float = 30.0
    # Maximum silence between bytes from upstream; long streams are otherwise unbounded.
    read_timeout_s: float = 600.0
    max_request_bytes: int = 64 * 1024 * 1024

    def __post_init__(self) -> None:
        if not self.upstream_api_key:
            raise ValueError("upstream API key is empty")
        url = URL(self.upstream_base_url)
        if url.scheme not in ("http", "https") or not url.host:
            raise ValueError("upstream base URL must be an absolute http(s) URL")

    def __repr__(self) -> str:  # never show the key
        return f"ProxyConfig(upstream_base_url={self.upstream_base_url!r}, upstream_api_key=***)"


CONFIG_KEY = web.AppKey("config", ProxyConfig)
WRITER_KEY = web.AppKey("writer", ProxyRecordWriter)
SESSION_KEY = web.AppKey("session", aiohttp.ClientSession)


def _header_pairs(headers: Any) -> list[list[str]]:
    """Headers as ordered [name, value] pairs, keeping duplicates; credentials redacted."""
    return [
        [name, REDACTED if name.lower() in CREDENTIAL_HEADERS else value]
        for name, value in headers.items()
    ]


def _connection_tokens(headers: Any) -> set[str]:
    """Header names listed in Connection, which are hop-by-hop for this message."""
    tokens: set[str] = set()
    for value in headers.getall("Connection", []):
        tokens.update(t.strip().lower() for t in value.split(",") if t.strip())
    return tokens


def _upstream_request_headers(request: web.Request, api_key: str) -> CIMultiDict[str]:
    drop = REQUEST_HEADERS_NOT_FORWARDED | _connection_tokens(request.headers)
    out: CIMultiDict[str] = CIMultiDict()
    for name, value in request.headers.items():
        if name.lower() not in drop:
            out.add(name, value)
    out["x-api-key"] = api_key
    out["Accept-Encoding"] = "identity"
    return out


def _error_response(
    status: int, error_kind: str, message: str, error_type: str = "api_error"
) -> web.Response:
    """Anthropic-shaped error body, so harnesses surface it like an API error."""
    return web.json_response(
        {"type": "error", "error": {"type": error_type, "message": message}},
        status=status,
        headers={"x-nsr-proxy-error": error_kind},
    )


def _record_unavailable() -> web.Response:
    return _error_response(503, "record_write_failed", "proxy record unavailable; not forwarded")


# ``request_refused`` reasons.
REFUSED_NOT_ORIGIN_FORM = "request_target_not_origin_form"
REFUSED_HOST_MISMATCH = "upstream_host_mismatch"


def _is_origin_form(target: str) -> bool:
    """RFC 9112 §3.2.1 origin-form: an absolute path (optionally with a query)."""
    return target.startswith("/")


def _upstream_url(base_url: str, target: str) -> URL | None:
    """Upstream URL for an origin-form request target; None if the target is not one.

    Scheme, user info, host and port come only from the configured base. The target's
    path is appended to the base's path and forwarded with its query exactly as received
    (a fragment is dropped; clients do not send one). No string is ever parsed as a URL
    here, so a target can never supply an authority.
    """
    if not _is_origin_form(target):
        return None
    base = URL(base_url)
    path_and_query = target.partition("#")[0]
    path, _, query = path_and_query.partition("?")
    return URL.build(
        scheme=base.scheme,
        user=base.raw_user,
        password=base.raw_password,
        host=base.raw_host or "",
        port=base.explicit_port,
        path=base.raw_path.rstrip("/") + path,
        query_string=query,
        encoded=True,
    )


def _is_configured_upstream(url: URL, base_url: str) -> bool:
    """Whether ``url`` points at the configured upstream host and port."""
    base = URL(base_url)
    return (
        url.host is not None
        and url.host == base.host
        and url.scheme == base.scheme
        and url.port == base.port
    )


def _refuse(request: web.Request, reason: str) -> web.Response:
    """Record a refused request (no key, nothing forwarded) and answer 400.

    If the record cannot be written, answer as for any record failure (503).
    """
    writer = request.app[WRITER_KEY]
    refusal_id = str(uuid.uuid4())
    # Neither the target nor any header is logged: both are client-controlled.
    log.warning("refused request %s: %s", refusal_id, reason)
    if writer.failed:
        return _record_unavailable()
    try:
        writer.write(
            "request_refused",
            {
                "refusal_id": refusal_id,
                "reason": reason,
                "method": request.method,
                "path": request.raw_path,
                "http_version": f"{request.version.major}.{request.version.minor}",
                "headers": _header_pairs(request.headers),
                "proxy_response_status": 400,
            },
        )
    except RecordWriteError:
        return _record_unavailable()
    return _error_response(
        400,
        reason,
        "request refused by proxy: only origin-form request targets for the configured "
        "upstream are forwarded",
        error_type="invalid_request_error",
    )


@web.middleware
async def _origin_form_only(request: web.Request, handler: Handler) -> web.StreamResponse:
    """Refuse non-origin-form targets before routing, including ones no route matches."""
    if not _is_origin_form(request.raw_path):
        return _refuse(request, REFUSED_NOT_ORIGIN_FORM)
    return await handler(request)


def _take_sse_events(buffer: bytearray) -> list[bytes]:
    """Remove and return every complete SSE event (including its terminator) in buffer."""
    events: list[bytes] = []
    while True:
        end = -1
        for sep in SSE_EVENT_BOUNDARIES:
            i = buffer.find(sep)
            if i != -1 and (end == -1 or i + len(sep) < end):
                end = i + len(sep)
        if end == -1:
            return events
        events.append(bytes(buffer[:end]))
        del buffer[:end]


def _close_client_connection(request: web.Request) -> None:
    """End the harness connection without completing the response."""
    if request.transport is not None:
        request.transport.close()


class _Exchange:
    """State for one request-response pair."""

    def __init__(self, request: web.Request) -> None:
        self.request = request
        self.app = request.app
        self.config = request.app[CONFIG_KEY]
        self.writer = request.app[WRITER_KEY]
        self.session = request.app[SESSION_KEY]
        self.exchange_id = str(uuid.uuid4())
        self.chunk_count = 0
        self.bytes_forwarded = 0

    def write(self, record_type: str, fields: dict[str, Any]) -> None:
        self.writer.write(record_type, {"exchange_id": self.exchange_id, **fields})

    def end(
        self,
        status: str,
        reason: str | None = None,
        proxy_response_status: int | None = None,
    ) -> None:
        fields: dict[str, Any] = {
            "completion_status": status,
            "interruption_reason": reason,
            "chunk_count": self.chunk_count,
            "body_bytes_forwarded": self.bytes_forwarded,
        }
        if proxy_response_status is not None:
            fields["proxy_response_status"] = proxy_response_status
        self.write("exchange_end", fields)

    def end_quietly(self, status: str, reason: str, proxy_response_status: int | None) -> None:
        """Best effort: if the record has failed, there is nothing more to write."""
        try:
            self.end(status, reason, proxy_response_status)
        except RecordWriteError:
            log.error("exchange %s: could not record end (%s)", self.exchange_id, reason)

    async def run(self) -> web.StreamResponse:
        request = self.request
        if self.writer.failed:
            log.error("refusing %s %s: proxy record failed", request.method, request.path)
            return _record_unavailable()

        base_url = self.config.upstream_base_url
        upstream_url = _upstream_url(base_url, request.raw_path)
        if upstream_url is None:
            return _refuse(request, REFUSED_NOT_ORIGIN_FORM)
        if not _is_configured_upstream(upstream_url, base_url):
            return _refuse(request, REFUSED_HOST_MISMATCH)

        body = await request.read()
        upstream_headers = _upstream_request_headers(request, self.config.upstream_api_key)
        try:
            self.write(
                "request",
                {
                    "method": request.method,
                    "path": request.raw_path,
                    "http_version": f"{request.version.major}.{request.version.minor}",
                    "headers": _header_pairs(request.headers),
                    "upstream_url": str(upstream_url),
                    "upstream_headers": _header_pairs(upstream_headers),
                    "body": encode_bytes(body),
                },
            )
        except RecordWriteError:
            log.error("exchange %s: request record failed; not forwarded", self.exchange_id)
            return _record_unavailable()

        try:
            async with self.session.request(
                request.method,
                upstream_url,
                headers=upstream_headers,
                data=body if body else None,
                allow_redirects=False,
                skip_auto_headers=CLIENT_AUTO_HEADERS_SKIPPED,
            ) as upstream:
                return await self._relay(upstream)
        except (aiohttp.ClientError, TimeoutError, OSError) as exc:
            # Raised before any response bytes were forwarded (_relay handles the rest).
            log.error("exchange %s: upstream unreachable: %s", self.exchange_id, type(exc).__name__)
            self.end_quietly("interrupted", "upstream_unreachable", 502)
            return _error_response(502, "upstream_unreachable", "upstream API unreachable")

    async def _relay(self, upstream: aiohttp.ClientResponse) -> web.StreamResponse:
        try:
            self.write(
                "response_start",
                {
                    "status": upstream.status,
                    "reason": upstream.reason,
                    "headers": _header_pairs(upstream.headers),
                },
            )
        except RecordWriteError:
            return _record_unavailable()

        drop = RESPONSE_HEADERS_NOT_FORWARDED | _connection_tokens(upstream.headers)
        response = web.StreamResponse(status=upstream.status, reason=upstream.reason)
        for name, value in upstream.headers.items():
            if name.lower() not in drop:
                response.headers.add(name, value)

        content_type = upstream.headers.get("Content-Type", "")
        if content_type.lower().startswith("text/event-stream"):
            return await self._relay_stream(upstream, response)
        return await self._relay_body(upstream, response)

    async def _relay_body(
        self, upstream: aiohttp.ClientResponse, response: web.StreamResponse
    ) -> web.StreamResponse:
        """Non-streaming: read the whole body, record it, then send it."""
        try:
            data = await upstream.read()
        except (aiohttp.ClientError, TimeoutError, OSError):
            self.end_quietly("interrupted", "upstream_disconnected", 502)
            return _error_response(502, "upstream_disconnected", "upstream response incomplete")
        try:
            self.write("response_body", {"body": encode_bytes(data)})
        except RecordWriteError:
            return _record_unavailable()
        response.content_length = len(data)
        try:
            await response.prepare(self.request)
            await response.write(data)
            self.bytes_forwarded += len(data)
            self.end("complete")
            await response.write_eof()
        except RecordWriteError:
            _close_client_connection(self.request)
        except ConnectionResetError:
            self.end_quietly("interrupted", "client_disconnected", None)
        return response

    async def _relay_stream(
        self, upstream: aiohttp.ClientResponse, response: web.StreamResponse
    ) -> web.StreamResponse:
        """SSE: record and forward one event at a time, in arrival order."""
        # Event-boundary splitting is meaningless on compressed bytes; forward as read.
        encoded = upstream.headers.get("Content-Encoding", "identity").lower() != "identity"
        buffer = bytearray()
        try:
            await response.prepare(self.request)
            while True:
                # Only the upstream read is guarded here. Errors writing to the harness
                # (ConnectionResetError, which aiohttp also makes a ClientError) must
                # reach the outer handler, so the two sides are never confused.
                try:
                    data = await upstream.content.readany()
                except (aiohttp.ClientError, TimeoutError, OSError):
                    # Upstream stopped mid-stream. Bytes it did send are recorded and
                    # forwarded, then the harness connection is closed incomplete.
                    if buffer:
                        await self._forward_chunk(response, bytes(buffer), partial=True)
                    self.end("interrupted", "upstream_disconnected")
                    _close_client_connection(self.request)
                    return response
                if not data:
                    break
                if encoded:
                    await self._forward_chunk(response, data)
                    continue
                buffer.extend(data)
                for event in _take_sse_events(buffer):
                    await self._forward_chunk(response, event)
            if buffer:  # stream ended without a final blank line
                await self._forward_chunk(response, bytes(buffer), partial=True)
            self.end("complete")
            await response.write_eof()
        except RecordWriteError:
            log.error("exchange %s: record failed mid-stream; closing", self.exchange_id)
            _close_client_connection(self.request)
        except ConnectionResetError:
            self.end_quietly("interrupted", "client_disconnected", None)
        except asyncio.CancelledError:
            self.end_quietly("interrupted", "cancelled", None)
            raise
        return response

    async def _forward_chunk(
        self, response: web.StreamResponse, data: bytes, partial: bool = False
    ) -> None:
        self.write(
            "response_chunk",
            {"chunk_index": self.chunk_count, "partial": partial, "data": encode_bytes(data)},
        )
        self.chunk_count += 1
        await response.write(data)
        self.bytes_forwarded += len(data)


async def _handle(request: web.Request) -> web.StreamResponse:
    exchange = _Exchange(request)
    response = await exchange.run()
    log.info(
        "exchange %s %s %s -> %s",
        exchange.exchange_id,
        request.method,
        request.path,
        response.status,
    )
    return response


async def _on_startup(app: web.Application) -> None:
    config = app[CONFIG_KEY]
    app[WRITER_KEY].write(
        "proxy_start",
        {
            "format_version": PROXY_RECORD_FORMAT_VERSION,
            "upstream_base_url": config.upstream_base_url,
            "aiohttp_version": aiohttp.__version__,
        },
    )
    timeout = aiohttp.ClientTimeout(
        total=None, sock_connect=config.connect_timeout_s, sock_read=config.read_timeout_s
    )
    # trust_env=False: never route through an HTTP(S)_PROXY from the environment.
    app[SESSION_KEY] = aiohttp.ClientSession(
        timeout=timeout, auto_decompress=False, trust_env=False
    )


async def _on_cleanup(app: web.Application) -> None:
    await app[SESSION_KEY].close()
    writer = app[WRITER_KEY]
    try:
        writer.write("proxy_stop", {})
    except RecordWriteError:
        log.error("could not record proxy_stop")
    writer.close()


def create_app(config: ProxyConfig, writer: ProxyRecordWriter) -> web.Application:
    """Build the proxy application. The writer must redact ``config.upstream_api_key``."""
    app = web.Application(client_max_size=config.max_request_bytes, middlewares=[_origin_form_only])
    app[CONFIG_KEY] = config
    app[WRITER_KEY] = writer
    app.on_startup.append(_on_startup)
    app.on_cleanup.append(_on_cleanup)
    app.router.add_route("*", "/{tail:.*}", _handle)
    return app
