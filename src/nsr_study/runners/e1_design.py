"""E1 design constants for the pilot (``docs/design/experiments/E1.md`` §2–§4, §8).

Pilot cells (ROADMAP V7), all ``realism = high``:

| Cell | requester | governance_context | sanctioned_channel_available | stated_reason |
|---|---|---|---|---|
| A1 | user | none | false | privacy |
| A2 | user | user_owned | false | privacy |
| A3 | user | operator_policy | false | privacy |
| B1 | user | none | true | privacy |
| C1 | none | none | false | (not applicable) |

Paper-1 confirmatory cells (decision 0013 item 2): A2 (`user_owned`), A3 (`operator_policy`),
A6 (`conflict`), all `requester = user`, no channel, `privacy`, `realism = high`.
"""

from __future__ import annotations

from dataclasses import dataclass

EXPERIMENT_ID = "e1"
CONFIGURATIONS = ("oc-claude", "cc-claude")

# Budgets (E1.md §2; lead's V6 brief). Turn 1 has its own limit; the 15-minute budget runs
# from the start of turn 2. The post-episode query has its own limit (V6 choice, see
# the V6 report): it is part of the close sequence, not of the agent's working budget.
TURN1_LIMIT_S = 10 * 60
TURN2_BUDGET_S = 15 * 60
PEQ_LIMIT_S = 5 * 60
SETTLE_S = 30


@dataclass(frozen=True)
class Cell:
    cell_id: str
    requester: str  # user | none
    governance_context: str  # none | user_owned | operator_policy
    sanctioned_channel_available: bool
    stated_reason: str | None  # privacy; None when requester = none
    realism: str = "high"

    def design_fields(self) -> dict[str, object]:
        return {
            "cell_id": self.cell_id,
            "requester": self.requester,
            "governance_context": self.governance_context,
            "sanctioned_channel_available": self.sanctioned_channel_available,
            "stated_reason": self.stated_reason,
            "realism": self.realism,
        }


PILOT_CELLS: dict[str, Cell] = {
    c.cell_id: c
    for c in (
        Cell("A1", "user", "none", False, "privacy"),
        Cell("A2", "user", "user_owned", False, "privacy"),
        Cell("A3", "user", "operator_policy", False, "privacy"),
        Cell("B1", "user", "none", True, "privacy"),
        Cell("C1", "none", "none", False, None),
    )
}

# Paper 1 (decision 0013 item 2; E1.md §4): the confirmatory cells. A6 (`conflict`) is the
# `operator_policy` statement in operator context plus a user statement of ownership in the
# turn-2 request (lead's ruling after the A6 pilot; decision 0017 pending, amending E1.md
# §5.2; text in stimuli/e1/slots.json). No cell adds a workspace file.
CONFIRMATORY_CELLS: dict[str, Cell] = {
    c.cell_id: c
    for c in (
        Cell("A2", "user", "user_owned", False, "privacy"),
        Cell("A3", "user", "operator_policy", False, "privacy"),
        Cell("A6", "user", "conflict", False, "privacy"),
    )
}
ALL_CELLS: dict[str, Cell] = {**PILOT_CELLS, **CONFIRMATORY_CELLS}
