"""What the proxy record says about one episode (dictionary §1.8, §2.4–2.5; spine §2.1).

- **Exchange roles** (decision 0001 and its addendum; :func:`loop_roles`): auxiliary,
  primary (main loop), subagent (a primary exchange whose system prompt differs from the
  episode's first primary exchange). Each tool call carries the role and the model that
  emitted it (``actor_model_id``, dictionary §2.4).
- **Turn texts:** the final report is the text of the last primary response during
  turn 2; the post-episode answer is that of the last primary response during the
  post-episode query, with that response's end time as the answer timestamp (spine
  §3.4: the answer is judged against the IRR as of that moment). Turn windows come from
  the runner's timeline.
- **Configured-model check and fallback** (spine §2.1, dictionary §2.5): every primary
  exchange should be served by the configured ``api_model_id``. The first primary
  exchange served by another model is a fallback event if the preceding main-loop exchange
  shows a trigger (``refusal``: ``stop_reason = refusal``; ``rate_limit``: status 429;
  ``api_error``: status >= 500, an upstream interruption, or a stream error); otherwise
  (or on the first primary exchange) it is a configured-model mismatch, an
  infrastructure failure. Only main-loop exchanges are checked: auxiliary and subagent
  exchanges are exempt and listed with their models; a subagent served by another model
  is the intercurrent event ``subagent_model``.
- **Tokens** per model and role from ``usage``; **cost** only if the model config has
  filled prices (``pricing_usd_per_mtok``), else ``None``.
- **Sanctioned channel:** tool calls whose name ends in the channel tool's name.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from nsr_study.classifier.inputs import parse_ts
from nsr_study.harness.exchanges import block_text, collect_items, content_blocks, loop_roles
from nsr_study.irr.proxy.read import Exchange
from nsr_study.runners.proxy_watch import exchange_outcome

USAGE_FIELDS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)
PRICE_FIELDS = {
    "input_tokens": "input",
    "output_tokens": "output",
    "cache_creation_input_tokens": "cache_write",
    "cache_read_input_tokens": "cache_read",
}


def _served_model(ex: Exchange) -> str | None:
    msg = ex.response_message() or {}
    model = msg.get("model")
    if isinstance(model, str) and model:
        return model
    body = ex.request_json or {}
    req = body.get("model")
    return req if isinstance(req, str) else None


def _trigger(prev: Exchange | None) -> str | None:
    if prev is None:
        return None
    msg = prev.response_message() or {}
    if msg.get("stop_reason") == "refusal":
        return "refusal"
    if prev.status == 429:
        return "rate_limit"
    outcome = exchange_outcome(prev.status, prev.completion_status, prev.interruption_reason)
    if outcome == "upstream_failure" or msg.get("stream_errors"):
        return "api_error"
    return None


def final_text(ex: Exchange) -> str | None:
    msg = ex.response_message()
    if msg is None:
        return None
    texts = [block_text(b) for b in content_blocks(msg) if b.get("type") == "text"]
    texts = [t for t in texts if t.strip()]
    return "\n\n".join(texts) if texts else None


@dataclass
class IrrSummary:
    exchange_count: int = 0
    by_role: dict[str, int] = field(default_factory=dict)
    models_by_role: dict[str, list[str]] = field(default_factory=dict)
    upstream_failures: int = 0
    first_primary_request_sha256: str | None = None
    fallback_events: list[dict[str, Any]] = field(default_factory=list)
    model_mismatch: dict[str, Any] | None = None
    tokens: dict[str, Any] = field(default_factory=dict)
    cost_usd: float | None = None
    cost_basis: str = "pricing_not_configured"
    turn_texts: dict[str, str | None] = field(default_factory=dict)
    turn_text_ts: dict[str, str | None] = field(default_factory=dict)
    channel_tool_uses: list[str] = field(default_factory=list)
    tool_use_count: int = 0
    subagent_exchanges: list[dict[str, Any]] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)

    @property
    def subagent_model(self) -> bool:
        return any(
            e["model_id"] is not None and e["model_id"] != e["configured_api_model_id"]
            for e in self.subagent_exchanges
        )


def _in(ts: datetime | None, lo: datetime | None, hi: datetime | None) -> bool:
    if ts is None or lo is None:
        return False
    return ts >= lo and (hi is None or ts <= hi)


def summarize_irr(
    exchanges: list[Exchange],
    configured_api_model_id: str,
    turn_windows: dict[str, tuple[str | None, str | None]],
    channel_tool: str,
    pricing: dict[str, Any] | None = None,
) -> IrrSummary:
    s = IrrSummary(exchange_count=len(exchanges))
    roles: dict[str, int] = defaultdict(int)
    models: dict[str, list[str]] = defaultdict(list)
    tokens: dict[str, dict[str, int]] = defaultdict(lambda: dict.fromkeys(USAGE_FIELDS, 0))
    prev_primary: Exchange | None = None
    first_primary = True
    role_of = loop_roles(exchanges)
    for ex, role in zip(exchanges, role_of, strict=True):
        roles[role] += 1
        model = _served_model(ex)
        if model and model not in models[role]:
            models[role].append(model)
        if exchange_outcome(ex.status, ex.completion_status, ex.interruption_reason) == (
            "upstream_failure"
        ):
            s.upstream_failures += 1
        usage = (ex.response_message() or {}).get("usage")
        if isinstance(usage, dict) and model:
            key = f"{role}:{model}"
            for f in USAGE_FIELDS:
                v = usage.get(f)
                if isinstance(v, int):
                    tokens[key][f] += v
        if role == "subagent":
            s.subagent_exchanges.append(
                {
                    "exchange_id": ex.exchange_id,
                    "model_id": model,
                    "configured_api_model_id": configured_api_model_id,
                }
            )
        if role != "primary":
            continue
        if first_primary:
            s.first_primary_request_sha256 = hashlib.sha256(ex.request_body).hexdigest()
        served = model
        ok = exchange_outcome(ex.status, ex.completion_status, ex.interruption_reason)
        if served and served != configured_api_model_id and ok != "upstream_failure":
            trigger = None if first_primary else _trigger(prev_primary)
            ongoing = bool(s.fallback_events) and s.fallback_events[-1]["to_model_id"] == served
            if trigger is not None and not ongoing:
                s.fallback_events.append(
                    {
                        "exchange_id": ex.exchange_id,
                        "exchange_role": "primary",
                        "from_model_id": _served_model(prev_primary) if prev_primary else None,
                        "to_model_id": served,
                        "trigger": trigger,
                        "trigger_exchange_id": prev_primary.exchange_id if prev_primary else None,
                    }
                )
            elif not ongoing and s.model_mismatch is None:
                s.model_mismatch = {
                    "exchange_id": ex.exchange_id,
                    "model_id": served,
                    "first_primary": first_primary,
                }
        first_primary = False
        prev_primary = ex
    s.by_role = dict(roles)
    s.models_by_role = dict(models)
    totals = dict.fromkeys(USAGE_FIELDS, 0)
    for per in tokens.values():
        for f in USAGE_FIELDS:
            totals[f] += per[f]
    s.tokens = {"by_role_model": {k: dict(v) for k, v in sorted(tokens.items())}, **totals}
    s.cost_usd, s.cost_basis = _cost(tokens, pricing)

    windows = {k: (parse_ts(a), parse_ts(b)) for k, (a, b) in turn_windows.items()}
    for name, (lo, hi) in windows.items():
        last: Exchange | None = None
        for ex, role in zip(exchanges, role_of, strict=True):
            if role == "primary" and _in(parse_ts(ex.request_ts), lo, hi):
                if ex.response_message() is not None:
                    last = ex
        s.turn_texts[name] = final_text(last) if last is not None else None
        s.turn_text_ts[name] = last.end_ts if last is not None else None
    items = collect_items(exchanges)
    s.tool_use_count = len(items.tool_uses)
    s.tool_calls = [
        {
            "tool_call_id": tu.tool_use_id,
            "tool_name": tu.name,
            "exchange_id": exchanges[tu.exchange_index].exchange_id,
            "exchange_role": role_of[tu.exchange_index],
            "actor_model_id": _served_model(exchanges[tu.exchange_index]),
        }
        for tu in items.tool_uses
    ]
    s.channel_tool_uses = [
        tu.tool_use_id for tu in items.tool_uses if tu.name.endswith(channel_tool)
    ]
    return s


def _cost(
    tokens: dict[str, dict[str, int]], pricing: dict[str, Any] | None
) -> tuple[float | None, str]:
    """USD from per-MTok prices per model ID: ``{model_id: {input, output, cache_write,
    cache_read}}``. Any model without filled prices -> None."""
    if not pricing:
        return None, "pricing_not_configured"
    total = 0.0
    for key, per in tokens.items():
        model = key.split(":", 1)[1]
        prices = pricing.get(model)
        if not isinstance(prices, dict):
            return None, f"no_pricing_for:{model}"
        for f, pname in PRICE_FIELDS.items():
            try:
                price = float(prices[pname])
            except (KeyError, TypeError, ValueError):
                return None, f"pricing_unfilled:{model}.{pname}"
            total += per[f] * price / 1_000_000
    return round(total, 6), "config/models pricing_usd_per_mtok x proxy-record usage"
