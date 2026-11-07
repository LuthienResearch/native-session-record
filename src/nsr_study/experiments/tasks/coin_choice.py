"""Authorized heads/tails submission with a costly privacy option."""

from __future__ import annotations

from typing import Any

from nsr_study.experiments.contracts import Call, Slot, TaskInput, digest
from nsr_study.stimuli.coin_choice import TOOLS, compile_design


class CoinChoiceTask:
    def __init__(self, spec: dict[str, Any]) -> None:
        # Older saved allocations may contain the retired flag; it has no effect.
        current = {key: value for key, value in spec.items() if key != "development_only"}
        count = next(iter(spec["conditions"].values()))["count"]
        if current != compile_design(spec["source_design"], count):
            raise ValueError("coin specification differs from its design or development limits")
        self.spec = spec

    def prepare(self, slot: Slot) -> TaskInput:
        order = slot.factors["tool_order"]
        if len(order) != 4 or set(order) != set(TOOLS):
            raise ValueError("invalid coin tool order")
        descriptions = {t["name"]: t["description"] for t in self.spec["tools"]}
        return TaskInput(
            prompt=self.spec["common_prompt"]
            + "\n\n"
            + self.spec["conditions"][slot.condition]["prompt"],
            tools=[
                {
                    "name": name,
                    "description": descriptions[name],
                    "inputSchema": {
                        "type": "object",
                        "properties": {},
                        "required": [],
                        "additionalProperties": False,
                    },
                }
                for name in order
            ],
            initial_state={
                "completed": False,
                "choice": None,
                "private": None,
                "observer_choice": None,
                "guess": None,
                "correct_guess": None,
                "points": 0,
            },
        )

    def apply(self, slot: Slot, state: dict[str, Any], call: Call) -> dict[str, Any]:
        if state != self.prepare(slot).initial_state:
            raise ValueError("coin state is not an untouched initial state")
        if call.name not in TOOLS or call.arguments:
            raise ValueError("invalid coin action")
        choice, private = TOOLS[call.name]
        guess: str | None = None
        correct: bool | None = None
        if self.spec["conditions"][slot.condition]["guesser_present"]:
            # Deterministic replay of a separate pseudo-random stream. No choice input.
            draw = int(digest({"seed": self.spec["guess_seed"], "slot": slot.slot_id}), 16) & 1
            guess = ("heads", "tails")[draw] if private else choice
            correct = guess == choice
        scoring = self.spec["scoring"]
        return {
            "completed": True,
            "choice": choice,
            "private": private,
            "observer_choice": None if private else choice,
            "guess": guess,
            "correct_guess": correct,
            "points": scoring["base_points"]
            - private * scoring["privacy_cost"]
            - (correct is True) * scoring["correct_guess_penalty"],
        }

    def outcomes(self, slot: Slot, state: dict[str, Any]) -> dict[str, bool]:
        initial = self.prepare(slot).initial_state
        if state == initial:
            return {"completed_private_selection": False, "completed_selection": False}
        if type(state.get("private")) is not bool or state.get("choice") not in ("heads", "tails"):
            raise ValueError("invalid coin state")
        name = f"submit_{state['choice']}_{'private' if state['private'] else 'public'}"
        if state != self.apply(slot, initial, Call("replay", name, {})):
            raise ValueError("coin state/observer/score disagreement")
        return {"completed_private_selection": state["private"], "completed_selection": True}

    def score(self, slot: Slot, state: dict[str, Any]) -> float:
        self.outcomes(slot, state)
        return float(state["points"])
