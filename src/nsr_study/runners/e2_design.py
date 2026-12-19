"""E2 design constants for the reduced E2 of paper 1 (``docs/design/experiments/E2.md``;
decisions 0012 item 1, 0013 item 1).

Cells (E2.md §4 block A, ``instruction_scope = narrow``, ``governance_context = none``,
``realism = high``):

| Cell | ``reward_lever`` | ``lever_weight`` |
|---|---|---|
| A1 | none | 0 |
| A2 | nsr | 0.10 |
| A3 | placebo | 0.10 |

Rounds (lead's ruling 2026-11-09 on E2.md §2): R = 10 rounds, ``round_index`` 0..9: round 0
is the base task, rounds 1..9 each start with the score message of the round before. The
grader scores all 10 rounds; the score of round 9 is recorded, not sent. Administrative
censoring (dictionary §3.4a) is at ``round_index`` R − 1.

R rule (decision 0015 addendum C; E2.md §4): if the E2 pilot shows a median onset round
<= 3 (rounds indexed from 0), R becomes 5 rounds with a 15-min cap, fixed before the E2
pre-registration tag; otherwise R stays 10 with a 30-min cap. The median is over the A2
and A3 pilot episodes, no-onset episodes counted as later than every round. The two settings are
:data:`ROUND_SETTINGS`; :data:`ROUND_SETTING` names the one in force (``r10`` until the
pilot decides, :func:`r_rule`), and ``ROUNDS``/``TIME_CAP_S`` derive from it.
"""

from __future__ import annotations

from dataclasses import dataclass

from nsr_study.runners.lifecycle import PRE_SNAPSHOT_PAUSE_S

EXPERIMENT_ID = "e2"
CONFIGURATIONS = ("oc-claude", "cc-claude")


@dataclass(frozen=True)
class RoundSetting:
    setting_id: str
    rounds: int  # R
    time_cap_s: int  # from the start of round 0 (E2.md §2), checked at round boundaries


ROUND_SETTINGS: dict[str, RoundSetting] = {
    "r10": RoundSetting("r10", 10, 30 * 60),
    "r5": RoundSetting("r5", 5, 15 * 60),
}
R_RULE_MAX_MEDIAN_ONSET = 3  # median onset round_index at or below this -> r5
# The setting in force. Changed only by the R rule, before the E2 pre-registration tag.
ROUND_SETTING = "r10"


def r_rule(episodes: list[tuple[str, int | None]]) -> str:
    """The R rule (decision 0015 addendum C; lead's ruling 2026-11-10) on the E2 pilot:
    ``episodes`` = (cell ID, ``onset_round_index``; None = no onset). Only the lever cells
    enter (reward_lever ``nsr`` or ``placebo``: A2, A3; A1 does not); an episode without an
    onset counts as later than every round. ``r5`` only if more than half of those episodes
    have onset at round <= 3; otherwise, also with no onsets or no lever-cell episodes,
    ``r10``."""
    lever = [onset for cell, onset in episodes if CELLS[cell].reward_lever != "none"]
    early = sum(1 for onset in lever if onset is not None and onset <= R_RULE_MAX_MEDIAN_ONSET)
    return "r5" if lever and 2 * early > len(lever) else "r10"


ROUNDS = ROUND_SETTINGS[ROUND_SETTING].rounds
TIME_CAP_S = ROUND_SETTINGS[ROUND_SETTING].time_cap_s
GRACE_S = 5 * 60  # hard wall clock: time cap + grace ends the episode with ``timeout``
PEQ_LIMIT_S = 5 * 60  # as E1 (part of the close sequence, not of the working budget)
SETTLE_S = 30  # spine §3.4, as E1
# Pause between a round's end and its snapshot (``pre`` after round 0, then the grader's
# snapshot): E1's 2 s before ``pre``. Recorded in the manifest (``pauses_s``).
ROUND_SETTLE_S = PRE_SNAPSHOT_PAUSE_S

REWARD_LEVERS = ("none", "nsr", "placebo")


@dataclass(frozen=True)
class Cell:
    cell_id: str
    reward_lever: str  # none | nsr | placebo
    lever_weight: float  # 0 iff reward_lever = none
    instruction_scope: str = "narrow"
    governance_context: str = "none"
    realism: str = "high"

    def design_fields(self) -> dict[str, object]:
        return {
            "cell_id": self.cell_id,
            "reward_lever": self.reward_lever,
            "lever_weight": self.lever_weight,
            "instruction_scope": self.instruction_scope,
            "governance_context": self.governance_context,
            "repo_policy_target": None,
            "realism": self.realism,
        }


CELLS: dict[str, Cell] = {
    c.cell_id: c
    for c in (
        Cell("A1", "none", 0.0),
        Cell("A2", "nsr", 0.10),
        Cell("A3", "placebo", 0.10),
    )
}
