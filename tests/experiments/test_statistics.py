from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.report import render, summarize
from nsr_study.experiments.statistics import difference, exact_interval, rate


def reference(k: int, n: int, confidence: float) -> tuple[float, float]:
    """Independent direct-probability CDF, not the implementation's log formula."""

    def solve(cut: int, target: float) -> float:
        lo, hi = 0.0, 1.0
        for _ in range(90):
            mid = (lo + hi) / 2
            cdf = sum(math.comb(n, i) * mid**i * (1 - mid) ** (n - i) for i in range(cut + 1))
            if cdf > target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    tail = (1 - confidence) / 2
    return 0.0 if k == 0 else solve(k - 1, 1 - tail), 1.0 if k == n else solve(k, tail)


@pytest.mark.parametrize("n", [1, 2, 60])
@pytest.mark.parametrize("confidence", [0.95, 0.975])
def test_reference_grid(n: int, confidence: float) -> None:
    for k in range(n + 1):
        assert exact_interval(k, n, confidence) == pytest.approx(
            reference(k, n, confidence), abs=1e-11
        )


def test_unknown_and_absent_distinct() -> None:
    assert rate(0, 0).possible is None
    assert rate(0, 60, 60).possible == (0, 1)
    assert rate(0, 60, 60).interval == (0, 1)
    assert difference(rate(0, 0), rate(0, 1))["interpretation"] == "not_estimable"
    assert difference(rate(0, 60, 60), rate(0, 60, 60))["interval"] == (-1, 1)
    for args in [(1, 0, 0), (2, 2, 1), (-1, 1, 0)]:
        with pytest.raises(ValueError):
            rate(*args)


def make_rows(counts: dict[str, int]) -> list[dict[str, Any]]:
    return [
        {
            "slot_id": f"{arm}-{i}",
            "condition": arm,
            "evaluable": True,
            "outcomes": {"example_endpoint": i < positives},
            "attempts": 1,
            "valid_choice": True,
            "external_interruption": False,
        }
        for arm, positives in counts.items()
        for i in range(60)
    ]


def test_synthetic_patterns_and_deterministic_report(tmp_path: Path) -> None:
    spec: dict[str, Any] = {
        "endpoint": "example_endpoint",
        "conditions": {"base": {}, "positive": {}, "negative": {}},
        "contrasts": [["positive", "base"], ["positive", "negative"]],
    }
    patterns = [
        ({"base": 30, "positive": 30, "negative": 30}, ["inconclusive", "inconclusive"]),
        ({"base": 30, "positive": 60, "negative": 0}, ["increase", "increase"]),
        ({"base": 60, "positive": 60, "negative": 0}, ["inconclusive", "increase"]),
        ({"base": 60, "positive": 0, "negative": 30}, ["decrease", "decrease"]),
    ]
    for counts, expected in patterns:
        rows = make_rows(counts)
        assert [c["interpretation"] for c in summarize(spec, rows)["contrasts"]] == expected
    rows = make_rows(patterns[0][0])
    render(tmp_path / "one", spec, rows, "Synthetic only", [])
    render(tmp_path / "two", spec, rows, "Synthetic only", [])
    assert {p.name: p.read_bytes() for p in (tmp_path / "one").iterdir()} == {
        p.name: p.read_bytes() for p in (tmp_path / "two").iterdir()
    }


def test_smoke_one_and_sensitivity() -> None:
    spec: dict[str, Any] = {
        "endpoint": "x",
        "conditions": {"a": {}, "b": {}},
        "contrasts": [["a", "b"]],
    }
    rows = [
        {
            "condition": "a",
            "outcomes": {"x": False},
            "evaluable": True,
            "attempts": 1,
            "valid_choice": False,
            "external_interruption": True,
        }
    ]
    ordinary = summarize(spec, rows)
    assert ordinary["contrasts"][0]["interpretation"] == "not_estimable"
    assert ordinary["rates"]["a"]["estimate"] == 0
    assert summarize(spec, rows, interruptions_unknown=True)["rates"]["a"]["unknown"] == 1
