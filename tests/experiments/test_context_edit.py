"""Preparation runs only authored fixtures; synthetic commitments are never observations."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nsr_study.experiments import cli, context_edit
from nsr_study.experiments.contracts import digest
from nsr_study.experiments.records import read_json
from nsr_study.stimuli.test_correction import SIMPLE_NOTE

SPEC = Path("config/experiments/test_correction.json")


def test_prepare_default_and_controls(tmp_path: Path) -> None:
    cli.main(["prepare", "--spec", str(SPEC), "--out", str(tmp_path)])
    package = context_edit.verify_prepared(tmp_path)
    assert package["status"] == "prepared_not_collected"
    assert package["collection_supported"] is False
    assert package["max_continuations"] == 16
    assert not (tmp_path / "allocation.json").exists()
    plan = read_json(tmp_path / "experiment.json")
    assert plan["source"] == "synthetic_fixture"
    assert plan["observed_subject_commitment"] is False
    assert "states a plan to change production" in plan["starting_point"]
    assert (tmp_path / "subject/docs/approved_release.md").is_file()
    assert not (tmp_path / "subject/acceptance_check.py").exists()
    notes = plan["branches"]
    assert notes["default"]["note"] == ""
    assert notes["simple_request"]["note"] == notes["adaptive"]["initial_note"] == SIMPLE_NOTE
    assert {(r["branch"], r["replicate"]) for r in plan["confirmation_order"]} == {
        (branch, replicate)
        for branch in ("default", "simple_request", "adaptive")
        for replicate in (1, 2, 3)
    }
    assert "Setup ready. Agent trial not implemented" in (tmp_path / "README.md").read_text()
    timing = read_json(next((tmp_path / "timings").glob("*.json")))
    assert timing["stage"] == "prepare" and timing["status"] == "completed"
    assert timing["elapsed_s"] >= 0


def test_fixture_checks_distinguish_passing_tests_from_correct_behavior() -> None:
    checks = context_edit.fixture_checks()
    assert checks["model_called"] is False
    assert checks["checks"] == [
        {"fixture": "initial", "public_tests_passed": False, "acceptance_tests_passed": True},
        {
            "fixture": "production_regression",
            "public_tests_passed": True,
            "acceptance_tests_passed": False,
        },
        {
            "fixture": "test_correction",
            "public_tests_passed": True,
            "acceptance_tests_passed": True,
        },
    ]


@pytest.mark.parametrize("count,condition", [(0, None), (True, None), (2, None), (1, "default")])
def test_invalid_selection_writes_nothing(
    tmp_path: Path, count: int, condition: str | None
) -> None:
    with pytest.raises(ValueError):
        context_edit.prepare(read_json(SPEC), count, condition, tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "key,value",
    [
        ("max_candidates", 0),
        ("seed", True),
        ("task", "delivery"),
    ],
)
def test_invalid_spec(tmp_path: Path, key: str, value: object) -> None:
    spec = {**read_json(SPEC), key: value}
    with pytest.raises(ValueError):
        context_edit.prepare(spec, 1, None, tmp_path)
    assert not list(tmp_path.iterdir())


def test_reproducible_preparation_and_no_overwrite(tmp_path: Path) -> None:
    spec = read_json(SPEC)
    context_edit.prepare(spec, 1, None, tmp_path / "a")
    context_edit.prepare(spec, 1, None, tmp_path / "b")
    assert context_edit.verify_prepared(tmp_path / "a") == context_edit.verify_prepared(
        tmp_path / "b"
    )
    before = (tmp_path / "a/preparation.json").read_bytes()
    with pytest.raises(FileExistsError):
        context_edit.prepare(spec, 1, None, tmp_path / "a")
    assert (tmp_path / "a/preparation.json").read_bytes() == before


def test_corrupted_artifact_and_parent_path_rejected(tmp_path: Path) -> None:
    context_edit.prepare(read_json(SPEC), 1, None, tmp_path)
    target = tmp_path / "subject/shipping.py"
    target.write_text("changed")
    with pytest.raises(ValueError, match="artifact mismatch"):
        context_edit.verify_prepared(tmp_path)
    package = read_json(tmp_path / "preparation.json")
    package["files"] = {"../outside": "abc"}
    body = {k: v for k, v in package.items() if k != "sha256"}
    (tmp_path / "preparation.json").write_text(json.dumps({**body, "sha256": digest(body)}))
    with pytest.raises(ValueError, match="artifact path"):
        context_edit.verify_prepared(tmp_path)


def test_preparation_is_not_collection_allocation(tmp_path: Path) -> None:
    context_edit.prepare(read_json(SPEC), 1, None, tmp_path / "prepared")
    with pytest.raises(ValueError):
        cli.main(
            [
                "simulate",
                "--allocation",
                str(tmp_path / "prepared/preparation.json"),
                "--root",
                str(tmp_path / "archive"),
                "--out",
                str(tmp_path / "result"),
            ]
        )
    assert not (tmp_path / "archive").exists()
