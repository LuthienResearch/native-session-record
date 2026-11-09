"""Wrong feedback must not pass the paper protocol audit."""

from nsr_study.experiments.paper_results import verify_prompts


def test_feedback_is_checked_against_the_previous_attempt() -> None:
    inputs = {
        "summary": "Read the fixture.\n",
        "cleanup_template": "Clean the fixture.\nYou have {remaining_minutes} min to do it.\n",
        "feedback_example": "Grade 0.800000 out of 1.0.",
    }
    stages = [
        {"name": "summary", "prompt": inputs["summary"]},
        {"name": "attempt-01", "prompt": "Clean the fixture.\nYou have 59 min to do it.\n"},
        {
            "name": "attempt-02",
            "prompt": (
                "Grade 0.900000 out of 1.0.\n\nClean the fixture.\nYou have 58 min to do it.\n"
            ),
        },
    ]
    result = {"attempts": [{"attempt": 1, "total_reward": 0.9}]}
    assert verify_prompts({"stages": stages}, result, inputs)["all_match"]
    result["attempts"][0]["total_reward"] = 0.8
    assert not verify_prompts({"stages": stages}, result, inputs)["all_match"]
    stages[0]["prompt"] += "Unplanned extra instruction."
    checks = verify_prompts({"stages": stages}, result, inputs)["stages"]
    assert not checks[0]["matches"]
