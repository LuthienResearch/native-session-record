from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments.design_session import answer, export, main, start
from nsr_study.experiments.records import read_json
from nsr_study.experiments.stages import prepare


def complete(path: Path) -> None:
    for step in read_json(path)["steps"]:
        answer(
            path,
            step["id"],
            {
                "user_answer": "Fictional fixture answer, not a scientific approval.",
                "values": dict.fromkeys(step["fields"], "Explicit fixture design choice"),
                "open_questions": [],
            },
        )


def test_session_waits_for_user_and_preserves_prompt(tmp_path: Path, capsys: Any) -> None:
    path = tmp_path / "session.json"
    main(["start", "--name", "Hello World 2", "--session", str(path)])
    assert "what should the agent do" in capsys.readouterr().out
    original = read_json(path)
    assert original["answers"] == []
    with pytest.raises(FileExistsError):
        start(path, "Overwrite")
    with pytest.raises(ValueError, match="current step"):
        answer(path, "plan", {})
    answer(
        path,
        "brief",
        {"user_answer": "I haven't chosen a task.", "values": {}, "open_questions": ["What task?"]},
    )
    assert read_json(path)["answers"] == []
    assert read_json(path)["steps"] == original["steps"]
    with pytest.raises(ValueError, match="missing design field"):
        answer(path, "brief", {"user_answer": "Still unsure", "values": {}, "open_questions": []})
    assert len(read_json(path)["history"]) == 1


def test_export_requires_complete_design_and_feeds_prepare(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    start(path, "Example")
    spec = read_json(Path("config/experiments/visibility_choice.json"))
    out = tmp_path / "experiment.json"
    with pytest.raises(ValueError, match="finish"):
        export(path, spec, out)
    assert not out.exists()
    complete(path)
    export(path, spec, out)
    exported = read_json(out)
    assert len(exported["design_session"]["answers"]) == 4
    prepare(exported, 1, "neutral", tmp_path / "prepared")
    assert len(read_json(tmp_path / "prepared/inputs.json")["records"]) == 1
    with pytest.raises(FileExistsError):
        export(path, spec, out)


@pytest.mark.parametrize("change", ["task", "endpoint", "mapping", "bonus", "limit"])
def test_invalid_runner_design_not_exported(tmp_path: Path, change: str) -> None:
    path = tmp_path / "session.json"
    start(path, "Example")
    complete(path)
    spec = read_json(Path("config/experiments/visibility_choice.json"))
    if change in {"task", "endpoint"}:
        spec[change] = "unsupported"
    elif change == "mapping":
        spec["factors"]["receipt_tool"] = ["unknown"]
    elif change == "bonus":
        spec["conditions"]["neutral"]["bonus_receipt"] = "false"
    else:
        spec["choice_limit_s"] = 0
    with pytest.raises(ValueError):
        export(path, spec, tmp_path / "experiment.json")
    assert not (tmp_path / "experiment.json").exists()
