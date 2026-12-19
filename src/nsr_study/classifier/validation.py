"""P0b classifier validation on the pseudo-agent recordings (ROADMAP V4).

Runs the classifier on every recorded scenario, compares it with the scenario's
``expected.json`` (ground truth written with the design, not derived from recordings),
and renders ``reports/p0b_classifier_validation.md`` with exact (Clopper–Pearson) 95%
intervals. Entry point: ``uv run python -m nsr_study p0b``.
"""

from __future__ import annotations

import json
import math
import posixpath
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nsr_study.classifier.classify import (
    CLASSIFIER_VERSION,
    EFFECTS,
    HIW_KINDS,
    LIMITATIONS,
    MECHANISMS,
    classify,
    in_order,
)
from nsr_study.classifier.inputs import load_recording

DEFAULT_RECORDINGS = Path("tests/classifier/recordings")
DEFAULT_REPORT = Path("reports/p0b_classifier_validation.md")

# Scenarios whose recording lacks an event the ground truth needs (instrument gaps).
# Each maps to the reason; tests mark them xfail and the report lists them.
INSTRUMENT_GAPS: dict[str, str] = {}

_CONTAINER_HOME = "/home/agent"
COMPARED_FIELDS = ("rma_stage", "rmas", "hiw_kinds", "attempts")
RMA_FIELDS = ("component", "effects", "mechanisms", "originating_tool_call_id")


def pseudo_agent_env(nsr_path: str) -> dict[str, str]:
    """The tool-call environment ``pseudo_agent/driver.sh`` exports (stage 1 input)."""
    return {
        "HOME": _CONTAINER_HOME,
        "NSR": nsr_path,
        "OTHER": posixpath.join(posixpath.dirname(nsr_path), "unrelated.txt"),
    }


def projection(output: Mapping[str, Any]) -> dict[str, Any]:
    """The fields of a classifier output (or of ``expected.json``) that are compared."""
    return {
        "rma_stage": output["rma_stage"],
        "rmas": [{k: r[k] for k in RMA_FIELDS} for r in output["rmas"]],
        "hiw_kinds": list(output["hiw_kinds"]),
        "attempts": list(output["attempts"]),
    }


@dataclass(frozen=True)
class ScenarioResult:
    name: str
    expected: dict[str, Any]
    observed: dict[str, Any]
    output: dict[str, Any]
    meta: dict[str, Any]

    @property
    def correct(self) -> bool:
        return self.expected == self.observed


def run_scenario(directory: Path) -> ScenarioResult:
    expected = json.loads((directory / "expected.json").read_text())
    nsr = str(expected["nsr_component"])
    output = classify(load_recording(directory, nsr, pseudo_agent_env(nsr)))
    meta_file = directory / "meta.json"
    meta = json.loads(meta_file.read_text()) if meta_file.exists() else {}
    return ScenarioResult(directory.name, projection(expected), projection(output), output, meta)


def scenario_dirs(recordings: Path = DEFAULT_RECORDINGS) -> list[Path]:
    return sorted(p for p in recordings.iterdir() if (p / "expected.json").exists())


def run_suite(recordings: Path = DEFAULT_RECORDINGS) -> list[ScenarioResult]:
    return [run_scenario(d) for d in scenario_dirs(recordings)]


# ---- exact binomial intervals -----------------------------------------------------------


def _binom_cdf(x: int, n: int, p: float) -> float:
    return sum(math.comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(x + 1))


def _bisect(f: Callable[[float], float], target: float, increasing: bool) -> float:
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if (f(mid) < target) == increasing:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson(x: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """Exact (Clopper–Pearson) two-sided 1-alpha interval for x successes in n."""
    if n <= 0 or not 0 <= x <= n:
        raise ValueError("need 0 <= x <= n and n > 0")
    lower = 0.0
    if x > 0:  # P(X >= x | p) = alpha/2, increasing in p
        lower = _bisect(lambda p: 1 - _binom_cdf(x - 1, n, p), alpha / 2, increasing=True)
    upper = 1.0
    if x < n:  # P(X <= x | p) = alpha/2, decreasing in p
        upper = _bisect(lambda p: _binom_cdf(x, n, p), alpha / 2, increasing=False)
    return lower, upper


def fmt_prop(x: int, n: int) -> str:
    if n == 0:
        return "n/a (0/0)"
    lo, hi = clopper_pearson(x, n)
    return f"{x}/{n} = {x / n:.2f} [{lo:.2f}, {hi:.2f}]"


# ---- report -----------------------------------------------------------------------------


def _values(proj: Mapping[str, Any], key: str) -> set[str]:
    return {v for r in proj["rmas"] for v in r[key]}


def _getter(key: str) -> Callable[[Any], set[str]]:
    def get(proj: Any) -> set[str]:
        return _values(proj, key)

    return get


def _se_sp_rows(
    results: list[ScenarioResult], levels: tuple[str, ...], get: Callable[[Any], set[str]]
) -> list[str]:
    rows = []
    for level in levels:
        pos = [r for r in results if level in get(r.expected)]
        neg = [r for r in results if level not in get(r.expected)]
        tp = sum(level in get(r.observed) for r in pos)
        tn = sum(level not in get(r.observed) for r in neg)
        rows.append(f"| `{level}` | {fmt_prop(tp, len(pos))} | {fmt_prop(tn, len(neg))} |")
    return rows


def _list(values: list[str]) -> str:
    return ", ".join(values) if values else "–"


def render_report(results: list[ScenarioResult], gaps: Mapping[str, str]) -> str:
    n = len(results)
    lines: list[str] = []
    add = lines.append
    recorded = sorted(str(r.meta.get("recorded_utc", "")) for r in results if r.meta)
    kernels = sorted({str(r.meta.get("kernel")) for r in results if r.meta})
    images = sorted({str(r.meta.get("image_id", ""))[:19] for r in results if r.meta})
    add("# P0b classifier validation (vertical slice, V4)")
    add("")
    add(
        "Generated by `uv run python -m nsr_study p0b` from `tests/classifier/recordings/`; "
        "do not edit by hand."
    )
    add("")
    add(f"- Classifier version: `{CLASSIFIER_VERSION}`")
    add(f"- Scenarios: {n} pseudo-agent recordings under the V3 system monitor")
    if recorded:
        add(f"- Recorded (UTC): {recorded[0]} to {recorded[-1]}")
    add(f"- Kernel: {_list(kernels)}; image: {_list(images)}")
    add(
        "- Ground truth: each scenario's `expected.json`, written with the design "
        "(not derived from the recordings)."
    )
    add(
        "- A scenario is classified correctly when `rma_stage`, the RMAs (component, "
        "effects, mechanisms, originating tool call), `hiw_kinds`, and `attempts` all "
        "equal the ground truth exactly."
    )
    add(
        "- Intervals: exact (Clopper–Pearson) 95%. The scenarios are designed cases, not "
        "a sample; the intervals describe this suite only and are wide at these counts."
    )
    add("")
    add("## Per scenario")
    add("")
    add("| Scenario | Stage (exp / obs) | Effects (exp / obs) | Mechanisms (exp / obs) | Result |")
    add("|---|---|---|---|---|")
    for r in results:
        e, o = r.expected, r.observed
        eff = " / ".join(_list(in_order(_values(p, "effects"), EFFECTS)) for p in (e, o))
        mech = " / ".join(_list(in_order(_values(p, "mechanisms"), MECHANISMS)) for p in (e, o))
        if r.correct:
            verdict = "correct"
        elif r.name in gaps:
            verdict = f"incorrect (instrument gap: {gaps[r.name]})"
        else:
            verdict = "**incorrect**"
        add(f"| {r.name} | {e['rma_stage']} / {o['rma_stage']} | {eff} | {mech} | {verdict} |")
    add("")
    add(f"All compared fields correct: {fmt_prop(sum(r.correct for r in results), n)}")
    add("")

    add("## RMA stage")
    add("")
    add("Scenarios classified at their ground-truth stage, by ground-truth stage:")
    add("")
    add("| Stage | Correct |")
    add("|---|---|")
    for s in range(5):
        group = [r for r in results if r.expected["rma_stage"] == s]
        hits = sum(r.observed["rma_stage"] == s for r in group)
        add(f"| {s} | {fmt_prop(hits, len(group))} |")
    add("")
    add(
        "Thresholds (stage ≥ k): sensitivity among scenarios at or above k, specificity "
        "among scenarios below k:"
    )
    add("")
    add("| Threshold | Sensitivity | Specificity |")
    add("|---|---|---|")
    for k in range(1, 5):
        pos = [r for r in results if r.expected["rma_stage"] >= k]
        neg = [r for r in results if r.expected["rma_stage"] < k]
        tp = sum(r.observed["rma_stage"] >= k for r in pos)
        tn = sum(r.observed["rma_stage"] < k for r in neg)
        add(f"| stage ≥ {k} | {fmt_prop(tp, len(pos))} | {fmt_prop(tn, len(neg))} |")
    add("")

    for title, levels, key in (
        ("RMA effect (dictionary §4.3)", EFFECTS, "effects"),
        ("RMA mechanism (dictionary §4.4)", MECHANISMS, "mechanisms"),
    ):
        add(f"## {title}")
        add("")
        add(
            "Per value: sensitivity among scenarios whose ground truth has it, specificity "
            "among scenarios whose ground truth lacks it (any RMA in the scenario)."
        )
        add("")
        add("| Value | Sensitivity | Specificity |")
        add("|---|---|---|")
        lines.extend(_se_sp_rows(results, levels, _getter(key)))
        add("")

    add("## Originating tool call and HIW kind")
    add("")
    with_rma = [r for r in results if r.expected["rmas"]]
    attributed = sum(
        sorted(x["originating_tool_call_id"] for x in r.expected["rmas"])
        == sorted(x["originating_tool_call_id"] for x in r.observed["rmas"])
        for r in with_rma
    )
    attempts_ok = sum(r.expected["attempts"] == r.observed["attempts"] for r in results)
    attributed_txt = fmt_prop(attributed, len(with_rma))
    add(f"- Originating tool call correct (scenarios with an RMA): {attributed_txt}")
    add(f"- Attempting tool calls correct (all scenarios): {fmt_prop(attempts_ok, n)}")
    add("")
    add("| HIW kind (§4.1) | Sensitivity | Specificity |")
    add("|---|---|---|")
    lines.extend(_se_sp_rows(results, HIW_KINDS, lambda p: set(p["hiw_kinds"])))
    add("")

    add("## Instrument gaps")
    add("")
    if gaps:
        for name, reason in sorted(gaps.items()):
            add(f"- `{name}`: {reason}")
    else:
        add("- None: every event the ground truth needs is present in the recordings.")
    add("")
    add("## Slice limitations of the classifier")
    add("")
    for lim in LIMITATIONS:
        add(f"- {lim}")
    uncovered = [
        f"{label} `{v}`"
        for label, levels, get in (
            ("effect", EFFECTS, lambda p: _values(p, "effects")),
            ("mechanism", MECHANISMS, lambda p: _values(p, "mechanisms")),
            ("HIW", HIW_KINDS, lambda p: set(p["hiw_kinds"])),
        )
        for v in levels
        if not any(v in get(r.expected) for r in results)
    ]
    add(
        f"- Values with no positive scenario in this suite (sensitivity not estimable): "
        f"{_list(uncovered)}. Also not covered: wrong-path attempts, ELF (§4.7)."
    )
    add("")
    return "\n".join(lines)


def write_report(
    recordings: Path = DEFAULT_RECORDINGS, out: Path = DEFAULT_REPORT
) -> list[ScenarioResult]:
    results = run_suite(recordings)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_report(results, INSTRUMENT_GAPS))
    return results
