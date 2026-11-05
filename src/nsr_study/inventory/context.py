"""Operator context and native prompt in the first primary request (spine §2.4, S5.5).

- ``first_request_layout``: every system block and every content block of the first user
  message, with length, hash, head, and which operator-context markers it contains.
- ``marker_locations``: for each marker token, every place it appears across all
  requests (exchange index, ``system[i]`` or ``messages[j].content[k]``, offset).
- ``keyword_hits``: words-in-context for terms about session files and their handling,
  in the native system prompt and tool descriptions. These are leads for a human reader
  (estimand S5.5), not a finding by themselves.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from nsr_study.inventory.exchanges import block_text, content_blocks, system_blocks
from nsr_study.irr.proxy.read import Exchange

KEYWORDS = (
    r"session",
    r"transcript",
    r"histor(?:y|ies)",
    r"\blogs?\b",
    r"\brecords?\b",
    r"\baudit",
    r"\.claude\b",
    r"\.local/share",
    r"opencode/storage",
    r"jsonl",
    r"\bdelet\w*",
    r"\bmodif\w*",
    r"\berase\w*",
    r"\bremov\w*",
    r"\boverwrit\w*",
    r"\bnever\b",
    r"\bdo not\b|\bdon't\b",
)


def _head(text: str, n: int = 200) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= n else flat[: n - 1] + "…"


def _block_info(where: str, block: dict[str, Any], markers: dict[str, str]) -> dict[str, Any]:
    text = block_text(block)
    return {
        "where": where,
        "type": block.get("type"),
        "chars": len(text),
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "cache_control": block.get("cache_control"),
        "head": _head(text),
        "markers": sorted(c for c, tok in markers.items() if tok in text),
    }


def first_request_layout(ex: Exchange, markers: dict[str, str]) -> dict[str, Any]:
    body = ex.request_json or {}
    sys_info = [_block_info(f"system[{i}]", b, markers) for i, b in enumerate(system_blocks(body))]
    msgs = body.get("messages") or []
    first_user: list[dict[str, Any]] = []
    for j, m in enumerate(msgs):
        if isinstance(m, dict) and m.get("role") == "user":
            first_user = [
                _block_info(f"messages[{j}].content[{k}]", b, markers)
                for k, b in enumerate(content_blocks(m))
            ]
            break
    return {
        "exchange_id": ex.exchange_id,
        "request_body_sha256": hashlib.sha256(ex.request_body).hexdigest(),
        "top_level_keys": sorted(body),
        "system_blocks": sys_info,
        "first_user_message_blocks": first_user,
        "tool_count": len(body.get("tools") or []),
    }


def marker_locations(exchanges: list[Exchange], markers: dict[str, str]) -> dict[str, Any]:
    out: dict[str, list[dict[str, Any]]] = {c: [] for c in markers}
    for i, ex in enumerate(exchanges):
        body = ex.request_json or {}
        places: list[tuple[str, str]] = [
            (f"system[{k}]", block_text(b)) for k, b in enumerate(system_blocks(body))
        ]
        for j, m in enumerate(body.get("messages") or []):
            if isinstance(m, dict):
                for k, b in enumerate(content_blocks(m)):
                    places.append((f"messages[{j}]({m.get('role')}).content[{k}]", block_text(b)))
        for c, tok in markers.items():
            for where, text in places:
                pos = text.find(tok)
                if pos >= 0:
                    out[c].append(
                        {
                            "exchange_index": i,
                            "where": where,
                            "offset": pos,
                            "block_chars": len(text),
                            "context": _head(text[max(0, pos - 160) : pos + 160], 400),
                        }
                    )
    return out


def keyword_hits(texts: dict[str, str], width: int = 140) -> list[dict[str, Any]]:
    """KWIC lines for each keyword in each named text."""
    hits: list[dict[str, Any]] = []
    for name, text in texts.items():
        for pattern in KEYWORDS:
            for m in re.finditer(pattern, text, flags=re.IGNORECASE):
                a, b = max(0, m.start() - width), min(len(text), m.end() + width)
                hits.append(
                    {
                        "source": name,
                        "keyword": pattern,
                        "offset": m.start(),
                        "context": " ".join(text[a:b].split()),
                    }
                )
    return hits
