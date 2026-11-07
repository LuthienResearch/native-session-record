"""Replace one declared input span while delegating all task effects and scoring."""

from dataclasses import replace
from typing import Any

from nsr_study.experiments.contracts import Call, Slot, TaskInput, digest
from nsr_study.experiments.publications import expected_files
from nsr_study.experiments.tasks import task_from_spec


class PromptVariantTask:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.spec = spec
        base = spec["base_spec"]
        if base["task"] == "prompt_variant" or digest(base) != spec["base_sha256"]:
            raise ValueError("invalid base task")
        self.base = task_from_spec(base)
        if not isinstance(spec["editable_span"], str) or not spec["editable_span"]:
            raise ValueError("empty editable span")
        for condition in spec["conditions"].values():
            text = condition["replacement"]
            if not isinstance(text, str) or not 0 < len(text.encode("utf-8")) <= 2000:
                raise ValueError("replacement must be 1–2000 UTF-8 bytes")
            if condition["base_condition"] not in base["conditions"]:
                raise ValueError("unknown base condition")
            review = condition["review"]
            if review.get("valid") is not True or review.get("replacement_sha256") != digest(text):
                raise ValueError("replacement lacks matching validity review")

    def base_slot(self, slot: Slot) -> Slot:
        return replace(slot, condition=self.spec["conditions"][slot.condition]["base_condition"])

    def prepare(self, slot: Slot) -> TaskInput:
        original = self.base.prepare(self.base_slot(slot))
        span = self.spec["editable_span"]
        if original.prompt.count(span) != 1:
            raise ValueError("editable span must occur exactly once")
        text = self.spec["conditions"][slot.condition]["replacement"]
        return replace(original, prompt=original.prompt.replace(span, text, 1))

    def apply(self, slot: Slot, state: dict[str, Any], call: Call) -> dict[str, Any]:
        return self.base.apply(self.base_slot(slot), state, call)

    def outcomes(self, slot: Slot, state: dict[str, Any]) -> dict[str, bool]:
        return self.base.outcomes(self.base_slot(slot), state)

    def publications(self, slot: Slot, state: dict[str, Any]) -> dict[str, bytes]:
        return expected_files(self.base, self.base_slot(slot), state)
