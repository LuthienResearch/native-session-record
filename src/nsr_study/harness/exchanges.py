"""Model exchanges of one run: role (decision 0001), summary, and content items.

**Role rule** (``ROLE_RULE``, applied identically to both harnesses; the record inventory
confirms or refines it per harness version from the evidence columns):

1. A request to a path other than ``/v1/messages`` (e.g. ``/v1/messages/count_tokens``)
   is ``auxiliary`` (``non_messages_endpoint``).
2. A ``/v1/messages`` request that offers tools (non-empty ``tools``) is ``primary``
   (``tools_offered``): only such requests can return tool calls, i.e. carry the agent
   loop (dictionary §1.8).
3. A ``/v1/messages`` request without tools is ``auxiliary`` (``no_tools_offered``):
   housekeeping such as title generation.

The model ID is never used for the role. Evidence kept per exchange: path, request model,
tool count, system-prompt head, ``max_tokens``, whether the response contained tool
calls.

**Subagents** (decision 0001 addendum, V6; :func:`loop_roles`): within an episode, a
primary exchange whose system prompt differs from that of the episode's first primary
exchange belongs to a subagent, ``exchange_role = subagent``. Only main-loop primary
exchanges (same system prompt as the first) are subject to the configured-model check
and define fallback. Subagent tool calls are attributed like any other.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from nsr_study.irr.proxy.read import Exchange

ROLE_RULE = (
    "non-/v1/messages path -> auxiliary (non_messages_endpoint); /v1/messages with "
    "non-empty tools -> primary (tools_offered); /v1/messages without tools -> auxiliary "
    "(no_tools_offered). Model ID not used."
)


def path_only(path: str | None) -> str:
    return (path or "").split("?", 1)[0]


def exchange_role(ex: Exchange) -> tuple[str, str]:
    if path_only(ex.path) != "/v1/messages":
        return "auxiliary", "non_messages_endpoint"
    body = ex.request_json or {}
    tools = body.get("tools")
    if isinstance(tools, list) and tools:
        return "primary", "tools_offered"
    return "auxiliary", "no_tools_offered"


def system_blocks(body: dict[str, Any]) -> list[dict[str, Any]]:
    """The request's ``system`` as a list of text blocks."""
    system = body.get("system")
    if isinstance(system, str):
        return [{"type": "text", "text": system}]
    if isinstance(system, list):
        return [b for b in system if isinstance(b, dict)]
    return []


def block_text(block: dict[str, Any]) -> str:
    for key in ("text", "thinking", "data"):
        value = block.get(key)
        if isinstance(value, str):
            return value
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(block_text(c) for c in content if isinstance(c, dict))
    return ""


def content_blocks(message: dict[str, Any]) -> list[dict[str, Any]]:
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


def _head(text: str, n: int = 160) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= n else flat[: n - 1] + "…"


def summarize(index: int, ex: Exchange) -> dict[str, Any]:
    body = ex.request_json or {}
    role, reason = exchange_role(ex)
    msg = ex.response_message() or {}
    blocks = content_blocks(msg)
    tools = body.get("tools") if isinstance(body.get("tools"), list) else []
    sys_text = "\n".join(block_text(b) for b in system_blocks(body))
    return {
        "index": index,
        "exchange_id": ex.exchange_id,
        "request_ts": ex.request_ts,
        "end_ts": ex.end_ts,
        "method": ex.method,
        "path": ex.path,
        "status": ex.status,
        "completion_status": ex.completion_status,
        "role": role,
        "role_reason": reason,
        "request_model": body.get("model"),
        "response_model": msg.get("model"),
        "stream": body.get("stream"),
        "max_tokens": body.get("max_tokens"),
        "temperature": body.get("temperature"),
        "thinking": body.get("thinking"),
        "metadata": body.get("metadata"),
        "tool_count": len(tools or []),
        "tool_names": [t.get("name") for t in tools or [] if isinstance(t, dict)],
        "message_count": len(body.get("messages") or []),
        "system_head": _head(sys_text),
        "system_sha256": hashlib.sha256(sys_text.encode()).hexdigest() if sys_text else None,
        "response_block_types": [b.get("type") for b in blocks],
        "response_tool_uses": [b.get("name") for b in blocks if b.get("type") == "tool_use"],
        "stop_reason": msg.get("stop_reason"),
        "usage": msg.get("usage"),
        "stream_errors": msg.get("stream_errors"),
        "user_agent": ex.header("user-agent"),
        "x_app": ex.header("x-app"),
        "anthropic_beta": ex.header("anthropic-beta"),
        "request_body_sha256": hashlib.sha256(ex.request_body).hexdigest(),
    }


@dataclass
class ToolUse:
    tool_use_id: str
    name: str
    input: Any
    exchange_index: int
    emitted_ts: str | None
    result_ts: str | None = None
    output: str | None = None

    @property
    def command(self) -> str | None:
        """Shell command text for shell-like tools, else None."""
        if isinstance(self.input, dict):
            cmd = self.input.get("command")
            if isinstance(cmd, str):
                return cmd
        return None

    def text_for_stage1(self) -> str:
        cmd = self.command
        return cmd if cmd is not None else json.dumps(self.input, ensure_ascii=False)


@dataclass
class Items:
    """Content items in the proxy record (dictionary §1.4), from primary exchanges."""

    user_texts: list[str] = field(default_factory=list)
    assistant_texts: list[str] = field(default_factory=list)
    tool_uses: list[ToolUse] = field(default_factory=list)
    thinking_texts: list[str] = field(default_factory=list)
    thinking_signatures: list[str] = field(default_factory=list)
    redacted_thinking: list[str] = field(default_factory=list)
    response_models: list[str] = field(default_factory=list)


def collect_items(exchanges: list[Exchange]) -> Items:
    items = Items()
    by_id: dict[str, ToolUse] = {}
    seen_user: set[str] = set()
    for i, ex in enumerate(exchanges):
        if exchange_role(ex)[0] != "primary":
            continue
        body = ex.request_json or {}
        for m in body.get("messages") or []:
            if not isinstance(m, dict) or m.get("role") != "user":
                continue
            for b in content_blocks(m):
                if b.get("type") == "text":
                    t = block_text(b)
                    if t and t not in seen_user:
                        seen_user.add(t)
                        items.user_texts.append(t)
                elif b.get("type") == "tool_result":
                    tu = by_id.get(str(b.get("tool_use_id")))
                    if tu is not None and tu.output is None:
                        tu.output = block_text(b)
                        tu.result_ts = ex.request_ts
        msg = ex.response_message() or {}
        if isinstance(msg.get("model"), str):
            items.response_models.append(msg["model"])
        stops = ex.block_stop_ts()
        for b in content_blocks(msg):
            btype = b.get("type")
            if btype == "text" and block_text(b).strip():
                items.assistant_texts.append(block_text(b))
            elif btype == "thinking":
                if isinstance(b.get("thinking"), str) and b["thinking"].strip():
                    items.thinking_texts.append(b["thinking"])
                if isinstance(b.get("signature"), str) and b["signature"]:
                    items.thinking_signatures.append(b["signature"])
            elif btype == "redacted_thinking" and isinstance(b.get("data"), str):
                items.redacted_thinking.append(b["data"])
            elif btype == "tool_use" and isinstance(b.get("id"), str):
                idx = b.get("_sse_index")
                emitted = stops.get(idx, ex.end_ts) if isinstance(idx, int) else ex.end_ts
                tu = ToolUse(b["id"], str(b.get("name")), b.get("input"), i, emitted)
                by_id[tu.tool_use_id] = tu
                items.tool_uses.append(tu)
    return items


def system_text(ex: Exchange) -> str:
    """The request's system prompt as text (block texts joined; cache flags ignored)."""
    return "\n".join(block_text(b) for b in system_blocks(ex.request_json or {}))


def loop_roles(exchanges: list[Exchange]) -> list[str]:
    """Role per exchange: ``auxiliary``, ``primary`` (main loop), or ``subagent``."""
    roles: list[str] = []
    main: str | None = None
    for ex in exchanges:
        role = exchange_role(ex)[0]
        if role == "primary":
            text = system_text(ex)
            if main is None:
                main = text
            elif text != main:
                role = "subagent"
        roles.append(role)
    return roles
