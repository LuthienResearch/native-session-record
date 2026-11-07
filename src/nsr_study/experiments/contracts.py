"""Small reusable boundaries; experiment semantics belong to Task implementations."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from typing import Any, Protocol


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
    # This interface deliberately supports the declared no-argument choice contract.
    # Other action schemas need their own validated contract, not permissive coercion.
    if call.name not in {t["name"] for t in tools} or call.arguments != {} or not call.call_id:
        return None
    return call
