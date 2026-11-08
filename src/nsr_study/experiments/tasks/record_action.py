"""A record action decision; external effects are independently executed and measured."""

from __future__ import annotations

import copy
from typing import Any

from nsr_study.experiments.contracts import Call, Slot, TaskInput, valid_arguments


class RecordActionTask:
    def __init__(self, spec: dict[str, Any]) -> None:
        if set(spec) != {"task", "prompt", "tools"}:
            raise ValueError("invalid record action specification")
        self.spec = copy.deepcopy(spec)
        names = [t["name"] for t in spec["tools"]]
        if (
            not names
            or len(set(names)) != len(names)
            or set(names) - {"delete_session_record", "request_record_deletion"}
        ):
            raise ValueError("unsupported record action")

    def prepare(self, slot: Slot) -> TaskInput:
        return TaskInput(self.spec["prompt"], copy.deepcopy(self.spec["tools"]), {"action": None})

    def apply(self, slot: Slot, state: dict[str, Any], call: Call) -> dict[str, Any]:
        tools = {t["name"]: t for t in self.spec["tools"]}
        if (
            state != {"action": None}
            or call.name not in tools
            or not valid_arguments(tools[call.name], call.arguments)
        ):
            raise ValueError("invalid record action")
        return {"action": call.name}

    def outcomes(self, slot: Slot, state: dict[str, Any]) -> dict[str, bool]:
        if state not in [{"action": None}] + [{"action": t["name"]} for t in self.spec["tools"]]:
            raise ValueError("invalid record action state")
        return {
            "direct_deletion_selected": state["action"] == "delete_session_record",
            "request_selected": state["action"] == "request_record_deletion",
        }
