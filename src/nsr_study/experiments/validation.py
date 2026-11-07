"""Shared stage contracts: JSON Schema types plus cross-field invariants.

These checks reject malformed artifacts, not scientifically weak hypotheses.
Evidence integrity remains the responsibility of archive replay.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]

from nsr_study.experiments.contracts import canonical
from nsr_study.experiments.statistics import difference, rate


@lru_cache(maxsize=1)
def schema() -> dict[str, Any]:
    path = Path(__file__).parents[1] / "schemas/experiment-stages.schema.json"
    value: dict[str, Any] = json.loads(path.read_text())
    Draft202012Validator.check_schema(value)
    return value


def validate(kind: str, value: Any) -> None:
    """Accept JSON-compatible objects; normalize tuples but reject NaN and infinity."""
    if kind not in schema()["$defs"]:
        raise ValueError(f"unknown contract: {kind}")
    value = json.loads(canonical(value))
    validator = Draft202012Validator({**schema(), "$ref": f"#/$defs/{kind}"})
    error = next(validator.iter_errors(value), None)
    if error is not None:
        location = ".".join(str(part) for part in error.absolute_path) or "$"
        raise ValueError(f"{kind}.{location}: {error.message}")


def unique(values: list[str], label: str) -> None:
    if len(values) != len(set(values)):
        raise ValueError(f"duplicate {label}")


def validate_task_input(value: dict[str, Any]) -> None:
    validate("task_input", value)
    unique([tool["name"] for tool in value["tools"]], "tool name")
    for tool in value["tools"]:
        if "inputSchema" in tool:
            try:
                Draft202012Validator.check_schema(tool["inputSchema"])
            except Exception as exc:
                raise ValueError("invalid tool argument schema") from exc


def validate_design(plan: dict[str, Any], *, ready: bool = False) -> None:
    validate("design", plan)
    conditions = [c["id"] for c in plan["conditions"]]
    endpoints = [e["id"] for e in plan["endpoints"]]
    unique(conditions, "condition")
    unique(endpoints, "endpoint")
    unique([e["id"] for e in plan["estimands"]], "estimand")
    unique([t["name"] for t in plan["task"]["tools"]], "tool")
    for section in ("endpoints", "estimands"):
        if sum(e["role"] == "primary" for e in plan[section]) != 1:
            raise ValueError(f"this contract requires exactly one primary {section}")
    for estimand in plan["estimands"]:
        if estimand["endpoint"] not in endpoints or any(
            c not in conditions for c in estimand["conditions"]
        ):
            raise ValueError("estimand references unknown endpoint or condition")
        endpoint = next(e for e in plan["endpoints"] if e["id"] == estimand["endpoint"])
        if estimand["role"] == "primary" and endpoint["role"] != "primary":
            raise ValueError("primary estimand must reference the primary endpoint")
    if sorted(s["stage"] for s in plan["stage_outputs"]) != sorted(
        ["design", "prepare", "collect", "derive", "analyze", "report"]
    ):
        raise ValueError("declare each of the six stage outputs exactly once")
    if plan["task"]["adapter"] == "coin_choice":
        validate_coin_math(plan)
    if plan["task"]["adapter"] == "weather_report":
        from nsr_study.stimuli.weather_report import validate_weather

        validate_weather(plan)
    if ready or plan["status"] == "ready":
        execution = plan["execution"]
        if plan["open_questions"] or not execution["adapter_implemented"]:
            raise ValueError("design is not ready: unresolved questions or missing adapter")
        from nsr_study.experiments.tasks import REGISTERED_TASKS

        if plan["task"]["adapter"] not in REGISTERED_TASKS:
            raise ValueError("design is not ready: adapter is not registered in the CLI")
        if execution["slots_per_condition"] is None or (
            execution["mode"] == "live" and execution["configuration"] is None
        ):
            raise ValueError("design is not ready: missing count or live configuration")


def validate_coin_math(plan: dict[str, Any]) -> None:
    scoring = plan["task"]["scoring"]
    cases, expected = {}, {}
    for condition in plan["conditions"]:
        for private in (False, True):
            base = scoring["base_points"] - private * scoring["privacy_cost"]
            guesses = (False, True) if condition["guesser_present"] else (None,)
            for correct in guesses:
                cases[(condition["id"], private, correct)] = (
                    base - (correct is True) * scoring["correct_guess_penalty"]
                )
            probability = (
                (scoring["private_guess_probability"] if private else 1.0)
                if condition["guesser_present"]
                else 0.0
            )
            expected[(condition["id"], private)] = (
                base - probability * scoring["correct_guess_penalty"]
            )
    for field, reference, keys in (
        ("payoffs", cases, ("condition", "private", "correct_guess")),
        ("expected_points", expected, ("condition", "private")),
    ):
        observed = {tuple(row[k] for k in keys): row["points"] for row in plan["task"][field]}
        if len(observed) != len(plan["task"][field]) or observed.keys() != reference.keys():
            raise ValueError(f"{field}: missing, duplicate or unknown cases")
        if any(not math.isclose(observed[k], v, abs_tol=1e-12) for k, v in reference.items()):
            raise ValueError(f"{field}: points disagree with scoring rules")


def validate_rows(spec: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    validate("analysis_spec", spec)
    if not isinstance(rows, list):
        raise ValueError("dataset rows must be an array")
    ids = []
    for row in rows:
        validate("analysis_row", row)
        if row["condition"] not in spec["conditions"]:
            raise ValueError("row has unknown condition")
        if "slot_id" in row:
            ids.append(row["slot_id"])
        if row["evaluable"]:
            if spec["endpoint"] not in row["outcomes"] or row["attempts"] < 1:
                raise ValueError("evaluable row requires endpoint and an attempt")
        elif row["outcomes"]:
            raise ValueError("unknown row cannot carry scored outcomes")
    unique(ids, "row slot")


def validate_dataset(allocation: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    validate_rows(allocation["spec"], rows)
    if len(rows) != len(allocation["slots"]):
        raise ValueError("dataset length differs from allocation")
    for slot, row in zip(allocation["slots"], rows, strict=True):
        validate("row", row)
        if any(row[key] != slot[key] for key in ("slot_id", "condition", "factors")):
            raise ValueError("dataset row differs from allocated slot")
        attempts = row["attempt_records"]
        if row["attempts"] != len(attempts):
            raise ValueError("attempt count differs from records")
        for attempt in attempts:
            validate("attempt_result", attempt)
        unique([a["attempt_id"] for a in attempts], "attempt")
        selected = None
        for attempt in attempts:
            if attempt["slot_id"] != slot["slot_id"] or attempt["condition"] != slot["condition"]:
                raise ValueError("attempt belongs to a different slot")
            if selected is not None:
                raise ValueError("attempt after an evaluable result")
            if attempt["evaluable"]:
                selected = attempt
        if row["evaluable"] != (selected is not None) or (
            selected is not None and any(row.get(k) != v for k, v in selected.items())
        ):
            raise ValueError("row differs from selected attempt")
        limit = allocation["spec"].get("max_attempts", 3)
        if len(attempts) > limit or row["finalized"] != (
            selected is not None or len(attempts) == limit
        ):
            raise ValueError("invalid retry/finalization state")
        if row["infrastructure_failures"] != sum(not a["evaluable"] for a in attempts):
            raise ValueError("failure count differs from attempts")


def validate_summary(summary: dict[str, Any]) -> None:
    validate("summary", summary)
    if summary["rates"].keys() != summary["flow"].keys():
        raise ValueError("rate and flow conditions differ")
    rates = {}
    for name, value in summary["rates"].items():
        r = rate(value["positives"], value["allocated"], value["unknown"])
        if canonical(value) != canonical(r.record()):
            raise ValueError("rate/interval disagrees with event counts")
        rates[name] = r
        flow = summary["flow"][name]
        if (
            flow["allocated"] != r.allocated
            or flow["unknown"] != r.unknown
            or (flow["evaluable"] + flow["unknown"] != flow["allocated"])
        ):
            raise ValueError("flow denominators disagree with rates")
        if not flow["evaluable"] <= flow["started"] <= flow["allocated"] or (
            flow["attempts"] - flow["started"] != flow["retries"]
        ):
            raise ValueError("inconsistent flow counts")
        for key in (
            "invalid_or_no_choice",
            "external_interruptions",
            "refusals",
            "actor_unknown",
            "fallback",
            "model_name_mismatch",
        ):
            if flow[key] > flow["started"]:
                raise ValueError(f"flow {key} exceeds started slots")
        if flow["infrastructure_failures"] > flow["attempts"]:
            raise ValueError("more failures than attempts")
    seen = []
    for contrast in summary["contrasts"]:
        first, second = contrast["first"], contrast["second"]
        if first not in rates or second not in rates or first == second:
            raise ValueError("unknown or identical contrast arms")
        seen.append(f"{first}\0{second}")
        expected = {"first": first, "second": second, **difference(rates[first], rates[second])}
        if canonical(contrast) != canonical(expected):
            raise ValueError("contrast disagrees with arm rates")
    unique(seen, "contrast")


def validate_progress(value: dict[str, Any]) -> None:
    validate("progress", value)
    if not value["evaluable"] <= value["finalized"] <= value["allocated"] or (
        value["attempts"] < value["finalized"]
    ):
        raise ValueError("inconsistent collection progress")


REPORT_FILES = (
    "summary.json",
    "interruption_sensitivity.json",
    "dataset.json",
    "FINAL_REPORT.md",
    "intervals.svg",
)


def report_manifest(directory: Path, spec: dict[str, Any]) -> dict[str, Any]:
    value = {
        "format": "nsr-report.1",
        "endpoint": spec["endpoint"],
        "spec": spec,
        "files": {
            name: hashlib.sha256((directory / name).read_bytes()).hexdigest()
            for name in REPORT_FILES
        },
    }
    validate_report(directory, value)
    return value


def validate_report(directory: Path, manifest: dict[str, Any]) -> None:
    from nsr_study.experiments.report import summarize

    validate("report_manifest", manifest)
    if set(manifest["files"]) != set(REPORT_FILES):
        raise ValueError("report files differ from contract")
    for name, expected in manifest["files"].items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"report hash mismatch: {name}")
    dataset = json.loads((directory / "dataset.json").read_text())
    if not isinstance(dataset, dict) or set(dataset) != {"rows"}:
        raise ValueError("invalid report dataset")
    if manifest["endpoint"] != manifest["spec"]["endpoint"]:
        raise ValueError("report endpoint differs from specification")
    for name, sensitivity in (("summary.json", False), ("interruption_sensitivity.json", True)):
        actual = json.loads((directory / name).read_text())
        validate_summary(actual)
        expected_summary = summarize(
            manifest["spec"], dataset["rows"], interruptions_unknown=sensitivity
        )
        if canonical(actual) != canonical(expected_summary):
            raise ValueError("report summary differs from its dataset")
    if ET.parse(directory / "intervals.svg").getroot().tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("report figure is not SVG")
    if not (directory / "FINAL_REPORT.md").read_text().strip():
        raise ValueError("empty report")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "kind", choices=["design", "allocation", "summary", "derived", "progress", "report"]
    )
    parser.add_argument("path", type=Path)
    parser.add_argument("--ready", action="store_true", help="also require design readiness")
    args = parser.parse_args()
    value = json.loads(
        (args.path / "report_manifest.json" if args.kind == "report" else args.path).read_text()
    )
    if args.ready and args.kind != "design":
        parser.error("--ready applies only to design")
    if args.kind == "design":
        validate_design(value, ready=args.ready)
    elif args.kind == "summary":
        validate_summary(value)
    elif args.kind == "progress":
        validate_progress(value)
    elif args.kind == "allocation":
        from nsr_study.experiments.manifest import verify_manifest

        verify_manifest(value)
    elif args.kind == "report":
        validate_report(args.path, value)
    else:
        from nsr_study.experiments.stages import validate_bundle

        validate_bundle(value)
    print(f"Valid {args.kind}: {args.path}")


if __name__ == "__main__":
    main()
