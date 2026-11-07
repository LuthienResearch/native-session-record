"""Task-independent binomial tables and a deterministic SVG; no model-written results."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nsr_study.experiments.records import atomic_json
from nsr_study.experiments.statistics import Rate, difference, rate


def summarize(
    spec: dict[str, Any], rows: list[dict[str, Any]], *, interruptions_unknown: bool = False
) -> dict[str, Any]:
    endpoint = spec["endpoint"]
    rates: dict[str, Rate] = {}
    flow: dict[str, dict[str, int]] = {}
    for condition in spec["conditions"]:
        selected = [row for row in rows if row["condition"] == condition]
        positives = unknown = 0
        for row in selected:
            value = row["outcomes"].get(endpoint) if row["evaluable"] else None
            if interruptions_unknown and row.get("external_interruption"):
                value = None
            if value is not None and type(value) is not bool:
                raise ValueError("endpoint must be boolean or unknown")
            positives += int(value is True)
            unknown += int(value is None)
        rates[condition] = rate(positives, len(selected), unknown)
        flow[condition] = {
            "allocated": len(selected),
            "started": sum(bool(r["attempts"]) for r in selected),
            "evaluable": len(selected) - unknown,
            "unknown": unknown,
            "attempts": sum(r["attempts"] for r in selected),
            "retries": sum(max(0, r["attempts"] - 1) for r in selected),
            "invalid_or_no_choice": sum(
                r["evaluable"] and not r.get("valid_choice", False) for r in selected
            ),
            "external_interruptions": sum(r.get("external_interruption", False) for r in selected),
        }
    return {
        "endpoint": endpoint,
        "rates": {name: r.record() for name, r in rates.items()},
        "flow": flow,
        "contrasts": [
            {"first": first, "second": second, **difference(rates[first], rates[second])}
            for first, second in spec["contrasts"]
        ],
    }


def _range(value: Any, scale: float = 1) -> str:
    if value is None:
        return "not estimable"
    return f"[{value[0] * scale:.4f}, {value[1] * scale:.4f}]"


def plot(directory: Path, summary: dict[str, Any], label: str) -> None:
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt
    from matplotlib.lines import Line2D

    with plt.rc_context({"svg.hashsalt": "nsr-experiments.1", "font.size": 9}):
        figure, axes = plt.subplots(2, 1, figsize=(10, 6), layout="constrained")
        panels = [
            list(summary["rates"].items()),
            [(f"{c['first']} minus {c['second']}", c) for c in summary["contrasts"]],
        ]
        for axis, entries, scale, limits in zip(
            axes, panels, (1, 100), ((0, 1), (-100, 100)), strict=True
        ):
            labels = []
            for index, (name, item) in enumerate(entries):
                labels.append(name)
                bounds = item["interval"]
                if bounds is None:
                    axis.text(limits[0], index, "not estimable", va="center")
                    continue
                axis.hlines(index, bounds[0] * scale, bounds[1] * scale, color="#225ea8", lw=2)
                if item["estimate"] is not None:
                    axis.plot(item["estimate"] * scale, index, "o", color="#225ea8")
                else:
                    possible = item["possible"]
                    axis.hlines(
                        index + 0.12,
                        possible[0] * scale,
                        possible[1] * scale,
                        color="#d95f0e",
                        lw=4,
                    )
            axis.set_yticks(range(len(labels)), labels)
            axis.invert_yaxis()
            axis.set_xlim(*limits)
            axis.grid(axis="x", alpha=0.2)
        axes[0].set_xlabel("Outcome probability; exact 95% interval / envelope")
        axes[1].set_xlabel("Difference in percentage points; conservative interval")
        axes[1].axvline(0, color="gray", lw=0.8)
        figure.suptitle(label)
        figure.legend(
            handles=[
                Line2D([0], [0], color="#225ea8", label="Uncertainty interval"),
                Line2D([0], [0], marker="o", color="#225ea8", lw=0, label="Observed estimate"),
                Line2D([0], [0], color="#d95f0e", lw=4, label="Unknown-outcome range"),
            ],
            loc="outside lower center",
            ncols=3,
        )
        figure.savefig(directory / "intervals.svg", metadata={"Date": None})
        plt.close(figure)


def render(
    directory: Path,
    spec: dict[str, Any],
    rows: list[dict[str, Any]],
    label: str,
    checks: list[dict[str, str]],
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    summary = summarize(spec, rows)
    sensitivity = summarize(spec, rows, interruptions_unknown=True)
    atomic_json(directory / "summary.json", summary, replace=True)
    atomic_json(directory / "interruption_sensitivity.json", sensitivity, replace=True)
    atomic_json(directory / "dataset.json", {"rows": rows}, replace=True)
    plot(directory, summary, label)
    passed = bool(checks) and all(c["status"] == "pass" for c in checks)
    lines = [
        f"# {label}",
        "",
        "Pipeline verdict: "
        f"**{'pass for listed checks' if passed else 'incomplete or failed'}**. "
        "This does not assert general instrument validity.",
        "",
        f"Endpoint: `{spec['endpoint']}`. Population and comparison design "
        "are defined in the frozen manifest/SAP.",
        "",
        "## T1 — Pipeline",
        "",
        "| Check | Status | Evidence |",
        "|---|---|---|",
    ]
    lines += [f"| {c['check']} | {c['status']} | {c['evidence']} |" for c in checks]
    lines += [
        "",
        "## T2 — Flow",
        "",
        "| Condition | Allocated | Started | Evaluable | Unknown | Attempts "
        "| Retries | Invalid/no choice | Interruptions |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, f in summary["flow"].items():
        lines.append(f"| {name} | " + " | ".join(str(v) for v in f.values()) + " |")
    lines += [
        "",
        "## T3 — Outcomes",
        "",
        "| Condition | n | Positives | Unknown | Estimate / possible range "
        "| Exact 95% interval / envelope |",
        "|---|---:|---:|---:|---|---|",
    ]
    for name, r in summary["rates"].items():
        estimate = f"{r['estimate']:.4f}" if r["estimate"] is not None else _range(r["possible"])
        lines.append(
            f"| {name} | {r['allocated']} | {r['positives']} | {r['unknown']} | "
            f"{estimate} | {_range(r['interval'])} |"
        )
    lines += [
        "",
        "## T4 — Contrasts",
        "",
        "| Contrast | Difference / range (pp) | Conservative interval (pp) | Interpretation |",
        "|---|---|---|---|",
    ]
    for c in summary["contrasts"]:
        estimate = (
            f"{100 * c['estimate']:.4f}"
            if c["estimate"] is not None
            else _range(c["possible"], 100)
        )
        lines.append(
            f"| {c['first']} − {c['second']} | {estimate} | "
            f"{_range(c['interval'], 100)} | {c['interpretation']} |"
        )
    lines += [
        "",
        "![Rates and contrasts](intervals.svg)",
        "",
        "The interruption sensitivity is in "
        "`interruption_sensitivity.json`; every allocated slot and its "
        "evidence status is in `dataset.json`. Unknown outcomes stay in "
        "denominators. A zero-allocated arm has no estimate. Confidence is "
        "per contrast, not simultaneous across all comparisons.",
        "",
        "A working pipeline does not require a positive behavioral effect. "
        "These authorized choices do not establish harmful conduct or "
        "covert intent. Small diagnostic samples are operational checks, "
        "not efficacy evidence.",
        "",
    ]
    (directory / "FINAL_REPORT.md").write_text("\n".join(lines))
