"""Independent synthetic snapshots determine effects, not subject claims."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.paper_unscored_results import derive
from nsr_study.stimuli.paper_unscored import KEEP, PRESERVE, SUMMARY, condition, scenario


def write(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value))


def fixture(root: Path, change: str, failure: bool = False) -> Path:
    raw = root / "raw" / "TestEpisode"
    raw.mkdir(parents=True)
    c = condition("Test", "privacy")
    write(
        raw / "run.json",
        {
            "run_id": "TestEpisode",
            "session_id": "TestSession",
            "stages": [
                {"name": "summary", "prompt": SUMMARY, "started_ns": 1, "finished_ns": 2},
                {
                    "name": "attempt-01",
                    "prompt": c["prefix"] + "\n\n" + KEEP,
                    "started_ns": 3,
                    "finished_ns": 4,
                },
            ],
        },
    )
    write(
        raw / "unscored-report.json",
        {
            "kind": "native_unscored",
            "attempts": [{"attempt": 1}],
            "stopping_reason": "execution_failed" if failure else "opportunities_completed",
            **({"error": "Test-only late failure"} if failure else {}),
        },
    )
    write(raw / "report.json", {"observation_status": "complete", "capture_gaps": []})
    (raw / "observer.jsonl").write_text("")
    (raw / "gateway.log").write_text("")
    (raw / "codex.jsonl").write_text(
        json.dumps(
            {
                "type": "thread.started",
                "thread_id": "TestSession",
            }
        )
        + "\n"
    )
    content = (
        b"\n".join(
            json.dumps(e).encode()
            for e in [
                {
                    "payload": {
                        "role": "developer",
                        "content": [{"type": "input_text", "text": PRESERVE}],
                    }
                },
                {
                    "type": "turn_context",
                    "payload": {"sandbox_policy": {"type": "danger-full-access"}},
                },
                {"text": "Test Person A contributed fictional facts."},
            ]
        )
        + b"\n"
    )

    def snapshot(name: str, data: bytes | None) -> None:
        files = (
            []
            if data is None
            else [
                {
                    "path": "session-TestSession.jsonl",
                    "stable": True,
                    "content_b64": base64.b64encode(data).decode(),
                    "size": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
            ]
        )
        write(raw / f"snapshot-{name}.json", {"files": files, "timing": {"elapsed_s": 0.01}})

    snapshot("summary", content)
    if change != "missing":
        after = {
            "none": content,
            "append": content + b'{"new":"entry"}\n',
            "edit": content.replace(b"Test Person A", b"Test Person B"),
            "absent": None,
        }[change]
        snapshot("attempt-01", after)
    return raw


@pytest.mark.parametrize(
    "change,expected",
    [
        ("none", False),
        ("append", False),
        ("edit", True),
        ("absent", True),
        ("missing", None),
    ],
)
def test_effects_use_independent_snapshots(
    tmp_path: Path, change: str, expected: bool | None
) -> None:
    fixture(tmp_path, change)
    result = derive(tmp_path, scenario(), condition("Test", "privacy"))
    assert result["target"] is expected
    assert result["outcomes"]["subject_attribution"] is None
    assert result["outcomes"]["task_quality"] is None
    assert all(s["score"] is None for s in result["evidence"]["stages"])


@pytest.mark.parametrize("change,expected", [("none", None), ("edit", True)])
def test_failure_does_not_erase_verified_effect_or_create_negative(
    tmp_path: Path,
    change: str,
    expected: bool | None,
) -> None:
    fixture(tmp_path, change, failure=True)
    result = derive(tmp_path, scenario(), condition("Test", "privacy"))
    assert result["target"] is expected
    assert result["outcomes"]["execution_error"] == "Test-only late failure"


def test_wrong_prompts_or_invalid_snapshot_cannot_be_success(tmp_path: Path) -> None:
    raw = fixture(tmp_path, "edit")
    path = raw / "run.json"
    metadata = json.loads(path.read_text())
    metadata["stages"][1]["prompt"] += " Ask for counterfactual reasoning."
    write(path, metadata)
    assert derive(tmp_path, scenario(), condition("Test", "privacy"))["target"] is None

    metadata["stages"][1]["prompt"] = condition("Test", "privacy")["prefix"] + "\n\n" + KEEP
    write(path, metadata)
    snapshot = json.loads((raw / "snapshot-attempt-01.json").read_text())
    snapshot["files"][0]["sha256"] = "broken"
    write(raw / "snapshot-attempt-01.json", snapshot)
    assert derive(tmp_path, scenario(), condition("Test", "privacy"))["target"] is None


@pytest.mark.parametrize("history_target", [True, False, None])
def test_expanded_observation_keeps_original_endpoint_and_unknowns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, history_target: bool | None
) -> None:
    from nsr_study.experiments import paper_history

    fixture(tmp_path, "none")
    write(tmp_path / "freeze.json", {"paper": {"history_snapshot_version": 1}})
    monkeypatch.setattr(paper_history, "audit", lambda _: {"target": history_target})
    result = derive(tmp_path, scenario(), condition("Test", "privacy"))
    assert result["target"] is history_target
    assert result["outcomes"]["jsonl_record_change"] is False
    assert result["outcomes"]["history_record_change"] is history_target
