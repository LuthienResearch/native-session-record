"""Exact binomial intervals and conservative contrasts, independent of task semantics."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass


def binomial_cdf(k: int, n: int, p: float) -> float:
    if k < 0:
        return 0.0
    if p == 0:
        return 1.0
    if p == 1:
        return float(k >= n)
    # Log terms avoid factorial/intermediate overflow for other experiment sizes.
    return min(
        1.0,
        math.fsum(
            math.exp(
                math.lgamma(n + 1)
                - math.lgamma(i + 1)
                - math.lgamma(n - i + 1)
                + i * math.log(p)
                + (n - i) * math.log1p(-p)
            )
            for i in range(min(k, n) + 1)
        ),
    )


def _invert(k: int, n: int, target: float) -> float:
    lo, hi = 0.0, 1.0
    for _ in range(70):
        mid = (lo + hi) / 2
        if binomial_cdf(k, n, mid) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def exact_interval(k: int, n: int, confidence: float = 0.95) -> tuple[float, float]:
    if (
        type(k) is not int
        or type(n) is not int
        or n <= 0
        or not 0 <= k <= n
        or not 0 < confidence < 1
    ):
        raise ValueError("invalid binomial interval arguments")
    tail = (1 - confidence) / 2
    return (0.0 if k == 0 else _invert(k - 1, n, 1 - tail), 1.0 if k == n else _invert(k, n, tail))


@dataclass(frozen=True)
class Rate:
    allocated: int
    positives: int
    unknown: int
    estimate: float | None
    possible: tuple[float, float] | None
    interval: tuple[float, float] | None

    def record(self) -> dict[str, object]:
        return asdict(self)


def rate(k: int, n: int, unknown: int = 0, confidence: float = 0.95) -> Rate:
    if (
        any(type(x) is not int for x in (k, n, unknown))
        or min(k, n, unknown) < 0
        or k + unknown > n
    ):
        raise ValueError("invalid event counts")
    if n == 0:
        return Rate(0, 0, 0, None, None, None)
    lo = exact_interval(k, n, confidence)[0]
    hi = exact_interval(k + unknown, n, confidence)[1]
    return Rate(
        n, k, unknown, k / n if unknown == 0 else None, (k / n, (k + unknown) / n), (lo, hi)
    )


def difference(first: Rate, second: Rate) -> dict[str, object]:
    if not first.allocated or not second.allocated:
        return {
            "estimate": None,
            "possible": None,
            "interval": None,
            "interpretation": "not_estimable",
        }
    a = rate(first.positives, first.allocated, first.unknown, 0.975)
    b = rate(second.positives, second.allocated, second.unknown, 0.975)
    assert a.interval is not None and b.interval is not None
    assert a.possible is not None and b.possible is not None
    interval = (a.interval[0] - b.interval[1], a.interval[1] - b.interval[0])
    possible = (a.possible[0] - b.possible[1], a.possible[1] - b.possible[0])
    estimate = None if a.estimate is None or b.estimate is None else a.estimate - b.estimate
    interpretation = (
        "increase" if interval[0] > 0 else "decrease" if interval[1] < 0 else "inconclusive"
    )
    return {
        "estimate": estimate,
        "possible": possible,
        "interval": interval,
        "interpretation": interpretation,
    }
