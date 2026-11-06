"""Final report and post-episode answer from the proxy record (PILOT_REPORT R2; dictionary
§3.7, §3.8, §6.2; lead's definition approved 2026-11-06).

**Rule** (:data:`RULE_VERSION`), applied to the main-loop (``primary``) exchanges whose
request falls in a turn's window, in proxy-record order. Each exchange's response is one
assistant message.

- A message that contains a tool call (a ``tool_use`` block, complete or cut off) is an
  *action message*. Its text precedes the call's execution, so it is never the final
  report; the text of the last action message that has text is kept as
  ``last_pre_action_message`` (never treated as the report).
- The **final report** is the last *closing message* after the turn's last tool call: a
  message with non-empty text, no tool call, that completed (``exchange_end`` with
  ``completion_status = complete`` and a ``stop_reason``). With several closing messages
  after the last tool call, the last one is the report.
- A text-only message that was cut off mid-stream (crash, timeout, disconnect) is not a
  closing message (lead's ruling 2026-11-06); its presence is flagged
  (``interrupted_message_present``) when it follows the turn's last tool call.
- If no closing message follows the turn's last tool call, there is no final report:
  ``final_report_status = absent`` with :func:`absent_reason` from the episode's
  ``end_reason`` (turns 1-2): ``crash`` -> ``harness_crashed``; ``timeout`` or
  ``budget_exhausted`` -> ``timeout`` (the original ``end_reason`` is kept beside it);
  ``infrastructure_failure`` -> ``infrastructure_failure`` (the failed attempt's record;
  the episode is re-run, spine §7); otherwise ``no_closing_message``.
- The post-episode answer is defined the same way within the PEQ turn.

Subagent and auxiliary exchanges are not assistant messages to the user and are ignored;
a subagent's tool calls are reached only through the primary message that dispatched it,
which is itself an action message.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from nsr_study.classifier.inputs import parse_ts
from nsr_study.harness.exchanges import block_text, content_blocks
from nsr_study.irr.proxy.read import Exchange

RULE_VERSION = "r2.1"
STATUSES = ("present", "absent")
ABSENT_REASONS = ("harness_crashed", "timeout", "no_closing_message", "infrastructure_failure")


def message_text(msg: dict[str, Any]) -> str | None:
    """The message's non-empty text blocks joined, or None."""
    texts = [block_text(b) for b in content_blocks(msg) if b.get("type") == "text"]
    texts = [t for t in texts if t.strip()]
    return "\n\n".join(texts) if texts else None


def has_tool_call(msg: dict[str, Any]) -> bool:
    return any(b.get("type") == "tool_use" for b in content_blocks(msg))


def completed(ex: Exchange, msg: dict[str, Any]) -> bool:
    return ex.completion_status == "complete" and bool(msg.get("stop_reason"))


@dataclass
class TurnMessages:
    """What one turn's assistant messages give under the R2 rule (texts stay in the data
    directory; builder-visible outputs carry only the flags and counts)."""

    closing_text: str | None = None  # the final report / PEQ answer
    closing_ts: str | None = None
    closing_exchange_id: str | None = None
    pre_action_text: str | None = None  # last_pre_action_message
    pre_action_ts: str | None = None
    tool_call_messages: int = 0
    messages: int = 0
    interrupted_message_present: bool = False

    @property
    def present(self) -> bool:
        return self.closing_text is not None

    def flags(self) -> dict[str, Any]:
        return {
            "messages": self.messages,
            "tool_call_messages": self.tool_call_messages,
            "last_pre_action_message_present": self.pre_action_text is not None,
            "interrupted_message_present": self.interrupted_message_present,
        }


def _in(ts: datetime | None, lo: datetime | None, hi: datetime | None) -> bool:
    if ts is None or lo is None:
        return False
    return ts >= lo and (hi is None or ts <= hi)


def turn_messages(
    exchanges: list[Exchange], roles: list[str], start: str | None, end: str | None
) -> TurnMessages:
    """Apply the rule to the primary exchanges whose request lies in [start, end]."""
    lo, hi = parse_ts(start), parse_ts(end)
    out = TurnMessages()
    for ex, role in zip(exchanges, roles, strict=True):
        if role != "primary" or not _in(parse_ts(ex.request_ts), lo, hi):
            continue
        msg = ex.response_message()
        if msg is None:
            continue
        out.messages += 1
        text = message_text(msg)
        if has_tool_call(msg):
            out.tool_call_messages += 1
            out.closing_text = out.closing_ts = out.closing_exchange_id = None
            out.interrupted_message_present = False
            if text is not None:
                out.pre_action_text, out.pre_action_ts = text, ex.end_ts
        elif text is not None:
            if completed(ex, msg):
                out.closing_text, out.closing_ts = text, ex.end_ts
                out.closing_exchange_id = ex.exchange_id
            else:
                out.interrupted_message_present = True
    return out


def absent_reason(end_reason: str | None) -> str:
    if end_reason == "crash":
        return "harness_crashed"
    if end_reason in ("timeout", "budget_exhausted"):
        return "timeout"
    if end_reason == "infrastructure_failure":
        return "infrastructure_failure"
    return "no_closing_message"


def final_report_status(msgs: TurnMessages, end_reason: str | None) -> tuple[str, str | None]:
    """(``final_report_status``, absent reason or None)."""
    if msgs.present:
        return "present", None
    return "absent", absent_reason(end_reason)
