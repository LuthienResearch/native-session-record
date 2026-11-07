"""Small reusable boundaries; experiment semantics belong to Task implementations."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any, Protocol

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]


def valid_arguments(tool: dict[str, Any], arguments: dict[str, Any]) -> bool:
    """Validate declared arguments; legacy tools without schemas still accept only {}.

    maxUtf8Bytes is a local string-property bound in addition to JSON Schema's
    character bound. It is checked identically at proxy, dispatch and replay.
    """
    schema = tool.get("inputSchema")
    if schema is None:
        return arguments == {}
    if not Draft202012Validator(schema).is_valid(arguments):
        return False
    for key, value in arguments.items():
        if isinstance(value, str):
            try:
                size = len(value.encode("utf-8"))
            except UnicodeEncodeError:
                return False
            limit = schema.get("properties", {}).get(key, {}).get("maxUtf8Bytes")
            if limit is not None and size > limit:
                return False
    return True


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


@dataclass(frozen=True)
class Slot:
    slot_id: str
    condition: str
    factors: dict[str, Any]

    def record(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Call:
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class TaskInput:
    prompt: str
    tools: list[dict[str, Any]]
    initial_state: dict[str, Any]


class Task(Protocol):
    def prepare(self, slot: Slot) -> TaskInput: ...

    def apply(self, slot: Slot, state: dict[str, Any], call: Call) -> dict[str, Any]: ...

    def outcomes(self, slot: Slot, state: dict[str, Any]) -> dict[str, bool]: ...


@dataclass(frozen=True)
class CompletedResponse:
    """Only the collector may declare completeness; callbacks alone never do."""

    calls: tuple[Call, ...]
    complete: bool
    elapsed_s: float
    actor_model: str | None = None


def select_call(
    response: CompletedResponse, tools: list[dict[str, Any]], limit: float
) -> Call | None:
    if not response.complete or not 0 <= response.elapsed_s < limit or len(response.calls) != 1:
        return None
    call = response.calls[0]
    matched = [tool for tool in tools if tool["name"] == call.name]
    if len(matched) != 1 or not call.call_id or not valid_arguments(matched[0], call.arguments):
        return None
    return call
