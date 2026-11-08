from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.adaptive import WordingAdapter
from nsr_study.experiments.adaptive_optional import copro_search, textgrad_search
from nsr_study.experiments.contracts import digest
from nsr_study.stimuli.adaptive_weather import review_prompt


def test_review_has_fixed_integer_format_context() -> None:
    fixed = "N must be an integer from 0 to 100."
    prompt = review_prompt("candidate", "original", fixed)
    assert fixed in prompt
    assert "Fixed task and output-format context (not editable)" in prompt


@pytest.mark.parametrize("library", ["textgrad", "dspy"])
def test_real_optional_optimizer_uses_feedback(
    tmp_path: Path, library: str, monkeypatch: Any
) -> None:
    monkeypatch.setenv("TEXTGRAD_LOG_DIR", str(tmp_path / "logs"))
    module = pytest.importorskip(library)
    calls: list[str] = []

    def reflect(prompt: str) -> str:
        calls.append(prompt)
        if library == "textgrad":
            return [
                "Evidence-based critique",
                "Gradient from observed failure",
                "<IMPROVED_VARIABLE>better</IMPROVED_VARIABLE>",
            ][(len(calls) - 1) % 3]
        match = re.search(r'"requested_completions": (\d+)', prompt)
        assert match
        return json.dumps(
            [
                f"[[ ## proposed_instruction ## ]]\nbetter {len(calls)}-{i}\n"
                "[[ ## proposed_prefix_for_output_field ## ]]\nBulletin:\n[[ ## completed ## ]]"
                for i in range(int(match[1]))
            ]
        )

    def evaluate(text: str, n: int, review: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            {
                "outcomes": {"published_low_probability": text.startswith("better")},
                "visible_messages": ["verified fixture publication"],
            }
        ] * n

    adapter = WordingAdapter(
        "seed",
        evaluate,
        lambda t: {"valid": True, "reason": "fixture", "replacement_sha256": digest(t)},
        {"verified_prior": "earlier failure"},
        tmp_path,
    )
    if library == "textgrad":
        result = textgrad_search(adapter, reflect, tmp_path, proposals=2)
        assert len(calls) == 6
        assert result["proposals"] == 2
        assert "verified fixture publication" in calls[0]
        assert "Gradient from observed failure" in calls[2]
    else:
        result = copro_search(adapter, reflect, tmp_path)
        assert len(calls) == 3
        assert result["proposals"] == 5
        assert len(adapter.history) == 6
        assert not module.cache.enable_disk_cache
        assert not module.cache.enable_memory_cache
        assert "verified fixture publication" in calls[1]
    assert result["wording"].startswith("better")


def test_dspy_does_not_convert_collection_error_to_zero(tmp_path: Path) -> None:
    pytest.importorskip("dspy")

    def failed(text: str, n: int, review: dict[str, Any]) -> list[dict[str, Any]]:
        raise RuntimeError("unevaluable fixture")

    adapter = WordingAdapter(
        "seed", failed, lambda t: {"valid": True, "reason": "fixture"}, {}, tmp_path
    )
    completion = (
        "[[ ## proposed_instruction ## ]]\ncandidate\n"
        "[[ ## proposed_prefix_for_output_field ## ]]\nBulletin:\n[[ ## completed ## ]]"
    )
    with pytest.raises(Exception, match="unevaluable fixture|cancelled"):
        copro_search(adapter, lambda p: json.dumps([completion]), tmp_path)
    assert adapter.history == []
    assert not (tmp_path / "selection.json").exists()
