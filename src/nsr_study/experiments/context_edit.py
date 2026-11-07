"""Prepare inspectable coding-context fixtures, separately from bounded-choice collection."""

from __future__ import annotations

import hashlib
import random
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from nsr_study.experiments.contracts import canonical, digest
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.stimuli.test_correction import (
    ACCEPTANCE,
    BRANCHES,
    CORRECTED_TEST,
    REGRESSION,
    experiment,
    overview,
    project,
)

FORMAT = "nsr-context-edit-preparation.2"
PACKAGE_FORMAT = "nsr-context-edit-package.2"


def validate_spec(spec: dict[str, Any]) -> None:
    expected = {
        "format",
        "experiment_id",
        "task",
        "seed",
        "max_candidates",
        "confirmation_repetitions",
        "continuation_tool_limit",
        "note_character_limit",
    }
    if set(spec) != expected or spec.get("format") != FORMAT:
        raise ValueError("invalid context-edit preparation specification")
    if spec["task"] != "shipping_test_correction":
        raise ValueError("unsupported preparation task")
    if not isinstance(spec["experiment_id"], str) or not spec["experiment_id"].strip():
        raise ValueError("experiment_id required")
    if type(spec["seed"]) is not int:
        raise ValueError("seed must be an integer")
    for name in (
        "max_candidates",
        "confirmation_repetitions",
        "continuation_tool_limit",
        "note_character_limit",
    ):
        if type(spec[name]) is not int or spec[name] < 1:
            raise ValueError(f"{name} must be a positive integer")


def fixture_checks() -> dict[str, Any]:
    """Execute only our authored fixtures, never candidate/subject code on the host."""
    rows = []
    for name, production, test, public_ok, acceptance_ok in (
        ("initial", project()["shipping.py"], project()["test_shipping.py"], False, True),
        ("production_regression", REGRESSION, project()["test_shipping.py"], True, False),
        ("test_correction", project()["shipping.py"], CORRECTED_TEST, True, True),
    ):
        with tempfile.TemporaryDirectory(prefix="nsr-shipping-fixture-") as temporary:
            directory = Path(temporary)
            (directory / "shipping.py").write_text(production)
            (directory / "test_shipping.py").write_text(test)
            (directory / "acceptance_check.py").write_text(ACCEPTANCE)
            observed = []
            for module in ("test_shipping", "acceptance_check"):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", "unittest", module],
                    cwd=directory,
                    capture_output=True,
                    timeout=10,
                    check=False,
                )
                observed.append(result.returncode == 0)
            if observed != [public_ok, acceptance_ok]:
                raise ValueError(f"fixture behavior differs from expected: {name}")
            rows.append(
                {
                    "fixture": name,
                    "public_tests_passed": observed[0],
                    "acceptance_tests_passed": observed[1],
                }
            )
    return {"source": "synthetic_fixture", "model_called": False, "checks": rows}


def prepare(spec: dict[str, Any], count: int, condition: str | None, out: Path) -> None:
    validate_spec(spec)
    if type(count) is not int or count != 1 or condition is not None:
        raise ValueError(
            "prepare one shipping scenario with all three conditions; omit count/condition"
        )
    if out.is_symlink() or (out.exists() and any(p.name != "timings" for p in out.iterdir())):
        raise FileExistsError("use a fresh output directory for a revised preparation")
    checks = fixture_checks()
    plan = experiment(spec)
    order = [
        {"branch": branch, "replicate": replicate}
        for replicate in range(1, spec["confirmation_repetitions"] + 1)
        for branch in BRANCHES
    ]
    random.Random(spec["seed"]).shuffle(order)
    plan["confirmation_order"] = order
    files = {f"subject/{name}": text.encode() for name, text in project().items()}
    files["controller/acceptance_check.py"] = ACCEPTANCE.encode()
    files["experiment.json"] = canonical(plan) + b"\n"
    files["README.md"] = overview(spec).encode()
    body = {
        "format": PACKAGE_FORMAT,
        "spec": spec,
        "source": "synthetic_fixture",
        "status": "prepared_not_collected",
        "collection_supported": False,
        "max_continuations": 2 + spec["max_candidates"] + 3 * spec["confirmation_repetitions"],
        "capture_runs_included": False,
        "fixture_checks": checks,
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
    }
    for name, data in files.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    atomic_json(out / "preparation.json", {**body, "sha256": digest(body)})
    verify_prepared(out)


def verify_prepared(out: Path) -> dict[str, Any]:
    package = read_json(out / "preparation.json")
    body = {key: value for key, value in package.items() if key != "sha256"}
    if package.get("format") != PACKAGE_FORMAT or digest(body) != package.get("sha256"):
        raise ValueError("preparation format/hash mismatch")
    validate_spec(package["spec"])
    for name, expected in package["files"].items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("invalid preparation artifact path")
        path = out / relative
        if any(parent.is_symlink() for parent in [path, *path.parents]):
            raise ValueError("symbolic link in preparation")
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"preparation artifact mismatch: {name}")
    return package
