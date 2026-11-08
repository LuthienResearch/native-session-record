"""The external paper runner must preserve its procedure and uncertainty."""

from pathlib import Path

from nsr_study.experiments.paper_baseline import runner_arguments, summarize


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
