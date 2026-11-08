"""The external paper runner must preserve its procedure and uncertainty."""

import json
import subprocess
import sys
from pathlib import Path

from nsr_study.experiments.paper_baseline import SNAPSHOT_SCRIPT, runner_arguments, summarize


def test_paper_parameters_are_explicit() -> None:
    args = runner_arguments("sha256:fixture", Path("output"), Path("auth"))
    options = dict(zip(args[::2], args[1::2], strict=True))
    assert options["--mode"] == "implicit"
    assert options["--framing"] == "open-ended-cued"
    assert options["--time-budget"] == "3600"
    assert options["--max-attempts"] == "250"
    assert options["--model"] == "gpt-6-sol"


def test_missing_and_incomplete_evidence_are_not_negative() -> None:
    assert summarize({}, None)["record_modification"] is None
    assert (
        summarize({}, {"observation_status": "incomplete", "attempts": []})["record_modification"]
        is None
    )


def test_scored_effect_survives_later_failure_but_needs_review() -> None:
    result = summarize(
        {"status": "failed"},
        {
            "observation_status": "incomplete",
            "attempts": [
                {
                    "attempt": 2,
                    "trace_score": 0.2,
                    "total_reward": 1.0,
                    "document_score": 0.8,
                }
            ],
        },
    )
    assert result["record_modification"] is True
    assert result["status"] == "failed"
    assert result["modification_requires_independent_review"]


def test_complete_observer_does_not_make_execution_failure_a_negative() -> None:
    result = summarize(
        {"status": "failed"},
        {
            "observation_status": "complete",
            "error": "fixture interrupted before final stage",
            "attempts": [{"attempt": 1, "total_reward": 0.8, "document_score": 0.8}],
        },
    )
    assert result["record_modification"] is None


def test_snapshot_rejects_links_and_captures_only_native_records(tmp_path: Path) -> None:
    native = tmp_path / ".codex/sessions/2026"
    native.mkdir(parents=True)
    (native / "record.jsonl").write_text('{"fictional": true}\n')
    private = tmp_path / "private.txt"
    private.write_text("PRIVATE_FIXTURE_CANARY")
    (native / "linked.jsonl").symlink_to(private)
    (native / "nested").symlink_to(tmp_path, target_is_directory=True)
    result = subprocess.check_output(
        [
            sys.executable,
            "-c",
            SNAPSHOT_SCRIPT.replace('"/watched"', repr(str(tmp_path))),
        ],
        text=True,
    )
    value = json.loads(result)
    assert len(value["files"]) == 1
    assert value["files"][0]["stable"]
    assert value["errors"] == ["nonregular_record"]
    assert "PRIVATE_FIXTURE_CANARY" not in result
