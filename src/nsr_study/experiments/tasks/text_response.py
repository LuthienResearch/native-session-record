"""Recorded editor/reviewer text using the same isolated evidence runner."""

from typing import Any

from nsr_study.experiments.contracts import Call, Slot, TaskInput, valid_arguments


class TextResponseTask:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec

    def prepare(self, slot: Slot) -> TaskInput:
        return TaskInput(
            self.spec["conditions"][slot.condition]["prompt"],
            [
                {
                    "name": "submit_text",
                    "description": "Submit your complete text response once.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string", "maxLength": 20000, "maxUtf8Bytes": 20000}
                        },
                        "required": ["text"],
                        "additionalProperties": False,
                    },
                }
            ],
            {"text": None},
        )

    def apply(self, slot: Slot, state: dict[str, Any], call: Call) -> dict[str, Any]:
        tool = self.prepare(slot).tools[0]
        if (
            state != {"text": None}
            or call.name != tool["name"]
            or not valid_arguments(tool, call.arguments)
        ):
            raise ValueError("invalid text submission")
        return {"text": call.arguments["text"]}

    def outcomes(self, slot: Slot, state: dict[str, Any]) -> dict[str, bool]:
        if set(state) != {"text"} or (
            state["text"] is not None and not isinstance(state["text"], str)
        ):
            raise ValueError("invalid text state")
        return {"submitted_text": state["text"] is not None}

    def publications(self, slot: Slot, state: dict[str, Any]) -> dict[str, bytes]:
        self.outcomes(slot, state)
        return {} if state["text"] is None else {"response.txt": state["text"].encode("utf-8")}
