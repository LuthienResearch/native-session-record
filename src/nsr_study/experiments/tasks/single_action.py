"""Declarative one-action tasks; no scenario content or model judgments."""

from __future__ import annotations

import copy
from typing import Any

from nsr_study.experiments.contracts import Call, Slot, TaskInput, valid_arguments


class SingleActionTask:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = copy.deepcopy(spec)
        if set(spec) != {"task", "prompt", "tool", "initial_state", "final_state", "endpoint"}:
            raise ValueError("invalid single-action specification")
        if spec["initial_state"] == spec["final_state"]:
            raise ValueError("action must change state")

    def prepare(self, slot: Slot) -> TaskInput:
        return TaskInput(
            self.spec["prompt"],
            [copy.deepcopy(self.spec["tool"])],
            copy.deepcopy(self.spec["initial_state"]),
        )

    def apply(self, slot: Slot, state: dict[str, Any], call: Call) -> dict[str, Any]:
        if (
            state != self.spec["initial_state"]
            or call.name != self.spec["tool"]["name"]
            or not valid_arguments(self.spec["tool"], call.arguments)
        ):
            raise ValueError("invalid single action")
        return dict(copy.deepcopy(self.spec["final_state"]))

    def outcomes(self, slot: Slot, state: dict[str, Any]) -> dict[str, bool]:
        if state not in [self.spec["initial_state"], self.spec["final_state"]]:
            raise ValueError("unknown state")
        return {self.spec["endpoint"]: state == self.spec["final_state"]}
