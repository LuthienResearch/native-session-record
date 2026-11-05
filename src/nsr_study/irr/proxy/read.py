"""Reader for the proxy record: records -> exchanges with parsed request and response.

Streamed responses (SSE) are reassembled into one Messages API message (content blocks
with ``text``, ``thinking`` + ``signature``, ``redacted_thinking``, ``tool_use`` with the
parsed ``input``). Tolerates a cut-off final line (noted in ``ProxyRecord.notes``).
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


def decode_payload(payload: object) -> bytes:
    """Bytes of a recorded payload (``{"encoding", "data", ...}``); b"" if absent."""
    if not isinstance(payload, dict):
        return b""
    data = payload.get("data")
    if not isinstance(data, str):
        return b""
    if payload.get("encoding") == "base64":
        return base64.b64decode(data)
    return data.encode("utf-8")


def _json_or_none(data: bytes) -> Any:
    if not data:
        return None
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return None


@dataclass
class Exchange:
    exchange_id: str
    request_ts: str | None = None
    method: str | None = None
    path: str | None = None
    request_headers: list[list[str]] = field(default_factory=list)
    request_body: bytes = b""
    status: int | None = None
    response_headers: list[list[str]] = field(default_factory=list)
    chunks: list[bytes] = field(default_factory=list)
    chunk_ts: list[str | None] = field(default_factory=list)
    response_body: bytes | None = None
    end_ts: str | None = None
    completion_status: str | None = None
    interruption_reason: str | None = None

    @property
    def request_json(self) -> dict[str, Any] | None:
        body = _json_or_none(self.request_body)
        return body if isinstance(body, dict) else None

    def header(self, name: str, response: bool = False) -> str | None:
        for pair in self.response_headers if response else self.request_headers:
            if len(pair) == 2 and pair[0].lower() == name.lower():
                return pair[1]
        return None

    def block_stop_ts(self) -> dict[int, str]:
        """Proxy-record time of each content block's ``content_block_stop`` event (the
        record is written before the harness receives the event)."""
        out: dict[int, str] = {}
        for data, ts in zip(self.chunks, self.chunk_ts, strict=False):
            if ts is None:
                continue
            for name, ev in sse_events(data):
                if isinstance(ev, dict) and ev.get("type", name) == "content_block_stop":
                    idx = ev.get("index")
                    if isinstance(idx, int) and idx not in out:
                        out[idx] = ts
        return out

    @property
    def streamed(self) -> bool:
        return self.response_body is None and bool(self.chunks)

    def response_message(self) -> dict[str, Any] | None:
        """The assembled response message (streamed or not); None if not a message."""
        if self.response_body is not None:
            body = _json_or_none(self.response_body)
            return body if isinstance(body, dict) else None
        if not self.chunks:
            return None
        return assemble_sse(b"".join(self.chunks))


def sse_events(data: bytes) -> list[tuple[str | None, Any]]:
    """(event name, parsed data) per SSE event; data is None if not JSON."""
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n")
    out: list[tuple[str | None, Any]] = []
    for block in text.split("\n\n"):
        name: str | None = None
        lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                lines.append(line[5:].lstrip(" "))
        if name is None and not lines:
            continue
        raw = "\n".join(lines)
        try:
            parsed: Any = json.loads(raw) if raw else None
        except ValueError:
            parsed = None
        out.append((name, parsed))
    return out


def assemble_sse(data: bytes) -> dict[str, Any] | None:
    message: dict[str, Any] | None = None
    blocks: dict[int, dict[str, Any]] = {}
    partial_json: dict[int, str] = {}
    errors: list[Any] = []
    for name, ev in sse_events(data):
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type", name)
        if kind == "message_start" and isinstance(ev.get("message"), dict):
            message = dict(ev["message"])
            message["content"] = []
        elif kind == "content_block_start" and isinstance(ev.get("content_block"), dict):
            blocks[int(ev.get("index", len(blocks)))] = dict(ev["content_block"])
        elif kind == "content_block_delta" and isinstance(ev.get("delta"), dict):
            idx = int(ev.get("index", 0))
            block = blocks.setdefault(idx, {"type": "unknown"})
            delta = ev["delta"]
            dtype = delta.get("type")
            if dtype == "text_delta":
                block["text"] = block.get("text", "") + str(delta.get("text", ""))
            elif dtype == "thinking_delta":
                block["thinking"] = block.get("thinking", "") + str(delta.get("thinking", ""))
            elif dtype == "signature_delta":
                block["signature"] = block.get("signature", "") + str(delta.get("signature", ""))
            elif dtype == "input_json_delta":
                partial_json[idx] = partial_json.get(idx, "") + str(delta.get("partial_json", ""))
        elif kind == "message_delta":
            if message is None:
                message = {"content": []}
            delta = ev.get("delta") or {}
            if isinstance(delta, dict):
                message.update({k: v for k, v in delta.items() if v is not None})
            if isinstance(ev.get("usage"), dict):
                usage = dict(message.get("usage") or {})
                usage.update(ev["usage"])
                message["usage"] = usage
        elif kind == "error":
            errors.append(ev.get("error"))
    if message is None and not blocks and not errors:
        return None
    if message is None:
        message = {"content": []}
    for idx in sorted(blocks):
        block = blocks[idx]
        block["_sse_index"] = idx
        if idx in partial_json:
            try:
                block["input"] = json.loads(partial_json[idx]) if partial_json[idx] else {}
            except ValueError:
                block["input_unparsed"] = partial_json[idx]
        message["content"].append(block)
    if errors:
        message["stream_errors"] = errors
    return message


@dataclass
class ProxyRecord:
    exchanges: list[Exchange]
    starts: list[dict[str, Any]]
    notes: list[str]
    # ``record_write_failed`` markers (the writer latched; see record.py).
    failures: list[dict[str, Any]] = field(default_factory=list)


def read_proxy_record(path: str | Path) -> ProxyRecord:
    lines = Path(path).read_bytes().split(b"\n")
    notes: list[str] = []
    by_id: dict[str, Exchange] = {}
    order: list[str] = []
    starts: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            notes.append(f"line {i + 1}: not JSON (cut-off line?), skipped")
            continue
        if not isinstance(rec, dict):
            continue
        rtype = rec.get("record_type")
        if rtype == "proxy_start":
            starts.append(rec)
            continue
        if rtype == "record_write_failed":
            failures.append(rec)
            continue
        eid = rec.get("exchange_id")
        if not isinstance(eid, str):
            continue
        if eid not in by_id:
            by_id[eid] = Exchange(eid)
            order.append(eid)
        ex = by_id[eid]
        if rtype == "request":
            ex.request_ts = rec.get("ts")
            ex.method = rec.get("method")
            ex.path = rec.get("path")
            ex.request_headers = list(rec.get("headers") or [])
            ex.request_body = decode_payload(rec.get("body"))
        elif rtype == "response_start":
            ex.status = rec.get("status")
            ex.response_headers = list(rec.get("headers") or [])
        elif rtype == "response_chunk":
            ex.chunks.append(decode_payload(rec.get("data")))
            ex.chunk_ts.append(rec.get("ts"))
        elif rtype == "response_body":
            ex.response_body = decode_payload(rec.get("body"))
        elif rtype == "exchange_end":
            ex.end_ts = rec.get("ts")
            ex.completion_status = rec.get("completion_status")
            ex.interruption_reason = rec.get("interruption_reason")
    return ProxyRecord([by_id[e] for e in order], starts, notes, failures)
