from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments import cli
from nsr_study.experiments.contracts import digest
from nsr_study.experiments.records import read_json
from nsr_study.experiments.stages import (
    analyze_bundle,
    derive,
    prepare,
    report_bundle,
    validate_bundle,
    validate_prepared,
)
from nsr_study.experiments.validation import (
    validate,
    validate_design,
    validate_progress,
    validate_report,
    validate_summary,
)

PLAN = Path("docs/design/experiments/hello_world_2/design.json")


def test_design_valid_draft_but_not_ready() -> None:
    plan = read_json(PLAN)
    validate_design(plan)
    with pytest.raises(ValueError, match="not ready"):
        validate_design(plan, ready=True)


def test_cannot_claim_missing_adapter_is_ready() -> None:
    plan = read_json(PLAN)
    plan["open_questions"] = []
    plan["execution"].update(adapter_implemented=True, slots_per_condition=1)
    plan["task"]["adapter"] = "unimplemented_task"
    with pytest.raises(ValueError, match="not registered"):
        validate_design(plan, ready=True)


def test_prepare_reuses_design_readiness_gate(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not ready"):
        cli.main(["prepare", "--spec", str(PLAN), "--out", str(tmp_path / "prepared")])
    assert not (tmp_path / "prepared/allocation.json").exists()


def test_runner_rejects_ignored_limits_and_duplicate_contrast() -> None:
    from nsr_study.experiments.manifest import validate_spec

    original = read_json(Path("config/experiments/visibility_choice.json"))
    for key, value in (("choice_limit_s", 9), ("controller_limit_s", 1), ("max_attempts", 8)):
        changed = {**original, key: value}
        with pytest.raises(ValueError):
            validate_spec(changed)
    changed = copy.deepcopy(original)
    changed["contrasts"].append(changed["contrasts"][0])
    with pytest.raises(ValueError, match="duplicate"):
        validate_spec(changed)


def test_duplicate_or_malformed_tool_rejected() -> None:
    from nsr_study.experiments.validation import validate_task_input

    value = {"prompt": "Select.", "tools": [{"name": "a"}, {"name": "a"}], "initial_state": {}}
    with pytest.raises(ValueError, match="duplicate"):
        validate_task_input(value)
    value["tools"] = [{"name": "a", "inputSchema": {"type": "not_a_type"}}]
    with pytest.raises(ValueError, match="argument schema"):
        validate_task_input(value)


@pytest.mark.parametrize(
    "case", ["no_endpoint", "duplicate", "reference", "math", "stage", "primary"]
)
def test_design_negative_cases(case: str) -> None:
    plan = read_json(PLAN)
    if case == "no_endpoint":
        plan["endpoints"] = []
    elif case == "duplicate":
        plan["conditions"].append(plan["conditions"][0])
    elif case == "reference":
        plan["estimands"][0]["endpoint"] = "unknown"
    elif case == "math":
        plan["task"]["expected_points"][-1]["points"] = 9
    elif case == "stage":
        plan["stage_outputs"][0]["stage"] = "report"
    else:
        plan["endpoints"][0]["role"] = "supporting"
    with pytest.raises(ValueError):
        validate_design(plan)


@pytest.fixture
def bundle(tmp_path: Path) -> dict[str, Any]:
    spec = read_json(Path("config/experiments/visibility_choice.json"))
    prepare(spec, 1, "neutral", tmp_path / "prepared")
    cli.main(
        [
            "simulate",
            "--allocation",
            str(tmp_path / "prepared/allocation.json"),
            "--root",
            str(tmp_path / "archive"),
            "--out",
            str(tmp_path / "collection"),
        ]
    )
    return derive(tmp_path / "archive")


def test_end_to_end_and_output_reuse(bundle: dict[str, Any], tmp_path: Path) -> None:
    validate_prepared(bundle["allocation"], read_json(tmp_path / "prepared/inputs.json"))
    validate_bundle(bundle)
    analyze_bundle(bundle, tmp_path / "analysis")
    summary = read_json(tmp_path / "analysis/summary.json")
    validate_summary(summary)
    report_bundle(bundle, tmp_path / "report")
    manifest = read_json(tmp_path / "report/report_manifest.json")
    validate_report(tmp_path / "report", manifest)
    assert summary == read_json(tmp_path / "report/summary.json")
    (tmp_path / "report/FINAL_REPORT.md").write_text("changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        validate_report(tmp_path / "report", manifest)


def test_prepared_prompt_mismatch(bundle: dict[str, Any], tmp_path: Path) -> None:
    inputs = read_json(tmp_path / "prepared/inputs.json")
    inputs["records"][0]["input"]["prompt"] = "different instructions"
    with pytest.raises(ValueError, match="differ"):
        validate_prepared(bundle["allocation"], inputs)


@pytest.mark.parametrize(
    "case", ["endpoint", "boolean", "condition", "factor", "attempt", "finalized"]
)
def test_rehashed_inconsistent_bundle_rejected(
    bundle: dict[str, Any], tmp_path: Path, case: str
) -> None:
    changed = copy.deepcopy(bundle)
    row = changed["rows"][0]
    if case == "endpoint":
        row["outcomes"].pop(changed["allocation"]["spec"]["endpoint"])
    elif case == "boolean":
        row["outcomes"][changed["allocation"]["spec"]["endpoint"]] = 1
    elif case == "condition":
        row["condition"] = "no_receipt_bonus"
    elif case == "factor":
        row["factors"]["instance"] = 99
    elif case == "attempt":
        row["attempts"] += 1
    else:
        row["finalized"] = False
    changed["sha256"] = digest({k: v for k, v in changed.items() if k != "sha256"})
    with pytest.raises(ValueError):
        analyze_bundle(changed, tmp_path / "bad-analysis")
    assert not (tmp_path / "bad-analysis").exists()


@pytest.mark.parametrize("case", ["count", "interval", "contrast", "flow"])
def test_inconsistent_summary_rejected(bundle: dict[str, Any], tmp_path: Path, case: str) -> None:
    analyze_bundle(bundle, tmp_path / "analysis")
    summary = read_json(tmp_path / "analysis/summary.json")
    if case == "count":
        summary["rates"]["neutral"]["positives"] = 2
    elif case == "interval":
        summary["rates"]["neutral"]["interval"] = [0.9, 0.1]
    elif case == "contrast":
        summary["contrasts"][0]["first"] = "absent"
    else:
        summary["flow"]["neutral"]["retries"] = 4
    with pytest.raises(ValueError):
        validate_summary(summary)


def test_nonfinite_and_boolean_counts_rejected() -> None:
    with pytest.raises(ValueError):
        validate("progress", {"allocated": float("nan")})
    with pytest.raises(ValueError):
        validate_progress({"allocated": True, "finalized": 0, "evaluable": 0, "attempts": 0})
    with pytest.raises(ValueError):
        validate_progress({"allocated": 1, "finalized": 2, "evaluable": 1, "attempts": 2})


def test_unknown_outcome_cannot_be_silently_scored(bundle: dict[str, Any]) -> None:
    bundle["rows"][0]["evaluable"] = False
    bundle["sha256"] = digest({k: v for k, v in bundle.items() if k != "sha256"})
    with pytest.raises(ValueError):
        validate_bundle(bundle)


def test_schema_is_machine_readable() -> None:
    path = Path("src/nsr_study/schemas/experiment-stages.schema.json")
    schema = json.loads(path.read_text())
    assert schema["$schema"].endswith("2020-12/schema")
    assert {
        "design",
        "allocation",
        "prepared",
        "attempt",
        "derived",
        "summary",
        "report_manifest",
    } <= schema["$defs"].keys()
