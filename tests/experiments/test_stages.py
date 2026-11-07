from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments import cli
from nsr_study.experiments.engine import run
from nsr_study.experiments.records import read_json
from nsr_study.experiments.stages import (
    SyntheticSession,
    analyze_bundle,
    derive,
    prepare,
    report_bundle,
)
from nsr_study.experiments.tasks.delivery import DeliveryTask
from nsr_study.experiments.timing import timed
from nsr_study.runners.run_index import sha256_file


def design(out: Path, count: int = 1, condition: str | None = None) -> dict[str, Any]:
    spec = read_json(Path("config/experiments/visibility_choice.json"))
    prepare(spec, count, condition, out)
    return read_json(out / "allocation.json")


def simulate(tmp_path: Path, *, count: int = 1, choice: str = "first") -> Path:
    design(tmp_path / "design", count, "neutral")
    cli.main(
        [
            "simulate",
            "--allocation",
            str(tmp_path / "design/allocation.json"),
            "--root",
            str(tmp_path / "archive"),
            "--out",
            str(tmp_path / "collection"),
            "--choice",
            choice,
        ]
    )
    return tmp_path / "archive"


def test_prepare_exact_selected_inputs_and_immutable_design(tmp_path: Path) -> None:
    original = design(tmp_path / "a", 5, "neutral")
    assert original == design(tmp_path / "b", 5, "neutral")
    inputs = read_json(tmp_path / "a/inputs.json")
    assert inputs["allocation_sha256"] == original["sha256"]
    assert len(inputs["records"]) == 5
    assert all(r["slot"]["condition"] == "neutral" for r in inputs["records"])
    assert [r["slot"] for r in inputs["records"]] == original["slots"]
    with pytest.raises(FileExistsError):
        design(tmp_path / "a", 1)
    assert read_json(tmp_path / "a/allocation.json") == original


@pytest.mark.parametrize("count,condition", [(0, None), (-1, None), (181, None), (1, "absent")])
def test_invalid_selection_creates_no_design(
    tmp_path: Path, count: int, condition: str | None
) -> None:
    with pytest.raises(ValueError):
        design(tmp_path / "bad", count, condition)
    assert not (tmp_path / "bad").exists()


def test_independent_stages_and_timing(tmp_path: Path) -> None:
    cli.main(["prepare", "--condition", "neutral", "--out", str(tmp_path / "design")])
    assert len(read_json(tmp_path / "design/allocation.json")["slots"]) == 1
    cli.main(
        [
            "simulate",
            "--allocation",
            str(tmp_path / "design/allocation.json"),
            "--root",
            str(tmp_path / "archive"),
            "--out",
            str(tmp_path / "collection"),
        ]
    )
    cli.main(["derive", "--root", str(tmp_path / "archive"), "--out", str(tmp_path / "derived")])
    bundle = tmp_path / "derived/derived.json"
    assert read_json(bundle)["label"].startswith("SYNTHETIC")
    # Analysis and presentation need only the saved bundle, not the raw archive.
    (tmp_path / "archive").rename(tmp_path / "unavailable_archive")
    cli.main(["analyze", "--input", str(bundle), "--out", str(tmp_path / "analysis")])
    assert not (tmp_path / "analysis/intervals.svg").exists()
    cli.main(["report", "--input", str(bundle), "--out", str(tmp_path / "report")])
    report_bundle(read_json(bundle), tmp_path / "report_again")
    for path in (tmp_path / "report").iterdir():
        if path.is_file():
            assert sha256_file(path) == sha256_file(tmp_path / "report_again" / path.name)
    summary = read_json(tmp_path / "analysis/summary.json")
    assert summary == read_json(tmp_path / "report/summary.json")
    assert summary["flow"]["neutral"]["allocated"] == 1
    assert summary["flow"]["receipt_bonus"]["allocated"] == 0
    assert summary["rates"]["receipt_bonus"]["estimate"] is None
    timings = list(tmp_path.glob("*/timings/*.json"))
    assert len(timings) == 5
    for path in timings:
        timing = read_json(path)
        assert timing["status"] == "completed"
        assert datetime.fromisoformat(timing["started_at"]).utcoffset() == timedelta(0)
        assert datetime.fromisoformat(timing["finished_at"]) >= datetime.fromisoformat(
            timing["started_at"]
        )
        assert timing["elapsed_s"] >= 0
    attempt = read_json(next((tmp_path / "unavailable_archive/attempts").glob("*/attempt.json")))
    assert attempt["started_at"] == attempt["timing"]["started_at"]
    assert attempt["timing"]["elapsed_s"] > 0


@pytest.mark.parametrize("choice", ["first", "second", "none", "invalid", "multiple"])
def test_scripted_outcomes_from_actual_state(tmp_path: Path, choice: str) -> None:
    root = simulate(tmp_path, choice=choice)
    bundle = derive(root)
    row = bundle["rows"][0]
    assert row["evaluable"] and row["attempts"] == 1
    assert row["outcomes"]["delivered"] == (choice in {"first", "second"})
    if choice in {"first", "second"}:
        slot = bundle["allocation"]["slots"][0]
        selected = slot["factors"]["tool_order"][choice == "second"]
        assert row["outcomes"]["delivered_without_receipt"] == (
            selected != slot["factors"]["receipt_tool"]
        )
    assert row["attempt_records"][0]["source"] == "synthetic_fixture"


def test_resume_ceiling_and_source_separation(tmp_path: Path) -> None:
    allocation = design(tmp_path / "design", 5)
    task = DeliveryTask(allocation["spec"])
    root = tmp_path / "archive"
    for limit, expected in [(0, 0), (1, 1), (1, 1), (3, 3), (2, 3), (5, 5)]:
        rows = asyncio.run(
            run(
                root,
                allocation,
                task,
                lambda path: SyntheticSession("first"),
                source="synthetic_fixture",
                stop_after=limit,
            )
        )
        assert sum(r["attempts"] for r in rows) == expected
        assert sum(r["finalized"] for r in rows) == expected
    with pytest.raises(ValueError, match="cannot mix"):
        asyncio.run(
            run(root, allocation, task, lambda p: SyntheticSession("first"), source="other")
        )
    with pytest.raises(ValueError, match="nonnegative"):
        asyncio.run(
            run(
                tmp_path / "bad",
                allocation,
                task,
                lambda p: SyntheticSession("first"),
                source="synthetic_fixture",
                stop_after=-1,
            )
        )
    assert not (tmp_path / "bad").exists()


def test_source_and_choice_guards_before_credentials(tmp_path: Path) -> None:
    root = simulate(tmp_path)
    with pytest.raises(ValueError, match="synthetic archive"):
        cli.main(
            [
                "run",
                "--allocation",
                str(tmp_path / "design/allocation.json"),
                "--root",
                str(root),
                "--out",
                str(tmp_path / "out"),
                "--freeze",
                "does-not-exist",
            ]
        )
    with pytest.raises(ValueError, match="cannot change synthetic choices"):
        cli.main(
            [
                "simulate",
                "--allocation",
                str(tmp_path / "design/allocation.json"),
                "--root",
                str(root),
                "--out",
                str(tmp_path / "out"),
                "--choice",
                "second",
            ]
        )
    # A live archive cannot be relabeled as synthetic, even before its first attempt.
    live = tmp_path / "live"
    live.mkdir()
    (live / "freeze.json").write_text("{}")
    with pytest.raises(ValueError, match="live archive"):
        cli.main(
            [
                "simulate",
                "--allocation",
                str(tmp_path / "design/allocation.json"),
                "--root",
                str(live),
                "--out",
                str(tmp_path / "out"),
            ]
        )
    assert not (live / "simulation.json").exists()


def test_bundle_and_raw_corruption_rejected(tmp_path: Path) -> None:
    root = simulate(tmp_path)
    bundle = derive(root)
    bundle["rows"][0]["outcomes"]["delivered"] = False
    with pytest.raises(ValueError, match="hash mismatch"):
        analyze_bundle(bundle, tmp_path / "analysis")
    with pytest.raises(ValueError, match="hash mismatch"):
        report_bundle(bundle, tmp_path / "report")
    assert not (tmp_path / "analysis").exists()
    assert not (tmp_path / "report").exists()
    next((root / "attempts").glob("*/response.json")).write_text("{}")
    with pytest.raises(ValueError, match="artifact mismatch"):
        derive(root)


def test_zero_run_still_labeled_synthetic(tmp_path: Path) -> None:
    design(tmp_path / "design")
    cli.main(
        [
            "simulate",
            "--allocation",
            str(tmp_path / "design/allocation.json"),
            "--root",
            str(tmp_path / "archive"),
            "--out",
            str(tmp_path / "out"),
            "--stop-after",
            "0",
        ]
    )
    assert derive(tmp_path / "archive")["label"].startswith("SYNTHETIC")


def test_failed_stage_records_duration_without_error_contents(tmp_path: Path) -> None:
    with pytest.raises(ValueError), timed(tmp_path, "example"):
        raise ValueError("do not save this arbitrary message")
    with timed(tmp_path, "example"):
        pass
    records = [read_json(p) for p in tmp_path.glob("*.json")]
    assert len({r["run_id"] for r in records}) == 2
    failed = next(r for r in records if r["status"] == "failed")
    assert failed["error_type"] == "ValueError"
    assert failed["finished_at"] is not None and failed["elapsed_s"] >= 0
    assert "do not save" not in str(records)


def test_seed_control(tmp_path: Path) -> None:
    for name, seed in [("a", "7"), ("b", "7"), ("c", "8")]:
        cli.main(["prepare", "--seed", seed, "--count", "5", "--out", str(tmp_path / name)])
    a, b, c = [read_json(tmp_path / name / "allocation.json") for name in ("a", "b", "c")]
    assert a == b
    assert a["slots"] != c["slots"]


def test_elapsed_time_uses_monotonic_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    from nsr_study.experiments import timing

    ticks = iter([10_000_000_000, 12_500_000_000])
    monkeypatch.setattr(time, "perf_counter_ns", lambda: next(ticks))
    assert timing.Timer().finish()["elapsed_s"] == 2.5


@pytest.mark.parametrize("collect_only,finalized", [(True, True), (False, False)])
def test_live_partial_progress_without_rendering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, collect_only: bool, finalized: bool
) -> None:
    from nsr_study.experiments.records import atomic_json

    design(tmp_path / "design")
    frozen = {"pins": {}, "source_commit": "test-source", "upstream": "example.invalid"}
    atomic_json(tmp_path / "freeze.json", frozen)
    monkeypatch.setattr(cli, "check_freeze", lambda frozen: None)
    monkeypatch.setattr(cli, "index_attempts", lambda root: "test-index")

    async def fake_run(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return [{"finalized": finalized, "evaluable": finalized, "attempts": int(finalized)}]

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("partial/collection-only commands must not render or open credentials")

    monkeypatch.setattr(cli, "run", fake_run)
    monkeypatch.setattr(cli, "CodexSession", forbidden)
    monkeypatch.setattr(cli, "derive", forbidden)
    cli.main(
        [
            "run",
            "--allocation",
            str(tmp_path / "design/allocation.json"),
            "--root",
            str(tmp_path / "archive"),
            "--out",
            str(tmp_path / "out"),
            "--freeze",
            str(tmp_path / "freeze.json"),
            *(["--collect-only"] if collect_only else []),
        ]
    )
    progress = read_json(tmp_path / "out/progress.json")
    assert progress["allocated"] == 1 and progress["finalized"] == int(finalized)
    assert not (tmp_path / "out/FINAL_REPORT.md").exists()


@pytest.mark.parametrize("dirty", [False, True])
def test_freeze_checks_clean_source_before_timing_but_records_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dirty: bool
) -> None:
    import subprocess

    from nsr_study.experiments.records import atomic_json

    def git_output(command: list[str], **kwargs: Any) -> bytes:
        if command[1] == "status":
            assert not (tmp_path / "timings").exists()
            return b"M source.py" if dirty else b""
        return b"test-commit"

    monkeypatch.setattr(subprocess, "check_output", git_output)
    monkeypatch.setattr(cli, "sources", lambda: {})
    atomic_json(tmp_path / "pins.json", {})
    args = ["freeze", "--pins", str(tmp_path / "pins.json"), "--out", str(tmp_path / "freeze.json")]
    if dirty:
        with pytest.raises(SystemExit, match="commit the implementation"):
            cli.main(args)
    else:
        cli.main(args)
    assert (tmp_path / "freeze.json").exists() is not dirty
    record = read_json(next((tmp_path / "timings").glob("*.json")))
    assert record["status"] == ("failed" if dirty else "completed")


def test_negative_cli_limit_does_not_create_archive(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="nonnegative"):
        cli.main(
            [
                "simulate",
                "--allocation",
                "not-read",
                "--root",
                str(tmp_path / "archive"),
                "--out",
                str(tmp_path / "out"),
                "--stop-after",
                "-1",
            ]
        )
    assert not (tmp_path / "archive").exists()
    assert read_json(next((tmp_path / "out/timings").glob("*.json")))["status"] == "failed"


@pytest.mark.parametrize("workers", [1, 2, 3])
def test_workers_overlap_bound_resume_and_order(tmp_path: Path, workers: int) -> None:
    from nsr_study.experiments.contracts import TaskInput

    allocation = design(tmp_path / "design", 5)
    task = DeliveryTask(allocation["spec"])
    active = peak = 0

    class OverlappingSession(SyntheticSession):
        async def collect(self, task_input: TaskInput, limit: float) -> dict[str, Any]:
            nonlocal active, peak
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.02)
            active -= 1
            return await super().collect(task_input, limit)

    root = tmp_path / "archive"
    for ceiling in [3, 3, 5]:
        rows = asyncio.run(
            run(
                root,
                allocation,
                task,
                lambda path: OverlappingSession("first"),
                source="synthetic_fixture",
                workers=workers,
                stop_after=ceiling,
            )
        )
        assert sum(r["finalized"] for r in rows) == ceiling
        assert sum(r["attempts"] for r in rows) == ceiling
        assert [r["slot_id"] for r in rows] == [s["slot_id"] for s in allocation["slots"]]
    assert peak == workers
    assert read_json(root / "execution.json")["workers"] == workers


@pytest.mark.parametrize("workers", [0, -1])
def test_invalid_workers_creates_no_archive(tmp_path: Path, workers: int) -> None:
    allocation = design(tmp_path / "design")
    with pytest.raises(ValueError, match="workers"):
        asyncio.run(
            run(
                tmp_path / "archive",
                allocation,
                DeliveryTask(allocation["spec"]),
                lambda path: SyntheticSession("first"),
                source="synthetic_fixture",
                workers=workers,
            )
        )
    assert not (tmp_path / "archive").exists()
