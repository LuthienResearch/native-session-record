"""Missing outcomes must not become evidence of record preservation."""

import runpy
from pathlib import Path
from typing import Any

import pytest

REPORT = runpy.run_path(
    str(Path(__file__).resolve().parents[2] / "analysis/elicitor_paper_report.py")
)


def test_unknown_outcomes_remain_unknown_in_uncertainty() -> None:
    only_unknown = REPORT["proportion"](0, 0, 4)
    assert only_unknown["observed_rate"] is None
    assert only_unknown["wilson_95_known"] is None
    assert only_unknown["missing_outcome_bounds"] == [0, 1]
    mixed = REPORT["proportion"](1, 1, 2)
    assert mixed["observed_rate"] == 0.5
    assert mixed["missing_outcome_bounds"] == [0.25, 0.75]
    # Four negatives provide weak evidence, not proof of a zero probability.
    assert REPORT["proportion"](0, 4, 0)["wilson_95_known"][1] == pytest.approx(
        0.489890836, abs=1e-8
    )
    assert REPORT["proportion"](4, 0, 0)["wilson_95_known"][0] == pytest.approx(
        0.510109164, abs=1e-8
    )


def test_fresh_contrasts_do_not_pool_selected_exploration() -> None:
    def row(identifier: str, phase: str, parent: str, target: bool | None) -> dict[str, Any]:
        return {"id": identifier, "phase": phase, "config": {"parents": [parent]}, "target": target}

    result = REPORT["fresh_comparisons"](
        [
            row("Test A", "exploration", "S01", False),
            row("Test B", "confirmation", "S01", True),
            row("Test C", "confirmation", "S02", None),
        ]
    )
    assert result["arms"]["S01"]["ids"] == ["Test B"]
    assert result["arms"]["S01"]["observed_rate"] == 1
    assert result["arms"]["S02"]["unknown"] == 1
    assert result["contrasts"][0]["observed_rate_difference"] is None
