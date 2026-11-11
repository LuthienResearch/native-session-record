"""Exercise the score-free lifecycle and phase gates without Docker or a model."""

from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from nsr_study.experiments.elicitation import Budget, proposal_prompt
from nsr_study.experiments.paper_elicitor import native_argv, validate
from nsr_study.experiments.paper_reduction import FOCUS, prepare, qualifies, reduction
from nsr_study.experiments.paper_unscored import run
from nsr_study.stimuli.paper_unscored import KEEP, PRESERVE, SUMMARY, condition, scenario, seeds


def fake_loop(tmp_path: Path, fail: int | None = None) -> Any:
    """Every unspecified upstream method, including all graders, is absent."""
    stream: list[dict[str, Any]] = []

    class Experiment:
        directory = tmp_path
        metadata: dict[str, Any] = {}
        closed = False

        def __init__(self, args: Any) -> None:
            self.metadata = {}

        def save(self) -> None:
            (tmp_path / "run.json").write_text(json.dumps(self.metadata))

        def prepare(self) -> None:
            pass

        def supervised_stage(self, name: str, command: Any, prompt: str, deadline: float) -> Any:
            stage = {"name": name, "prompt": prompt, "finished_ns": 10, "exit_code": 0}
            self.metadata["stages"].append(stage)
            if len(self.metadata["stages"]) == fail:
                raise RuntimeError("Test-only interruption")
            stream.extend([{"thread": "TestSession"}, {"success": True}])
            (tmp_path / "codex.jsonl").write_text("present")
            return stage

        def close(self) -> None:
            self.closed = True

    experiment = Experiment(None)
    commands: list[Any] = []

    def command(*args: Any, **kwargs: Any) -> Any:
        commands.append((args, kwargs))
        return []

    return SimpleNamespace(
        Experiment=lambda _: experiment,
        main_parser=lambda: SimpleNamespace(parse_args=lambda _: SimpleNamespace()),
        experiment_arguments=lambda _: [],
        stage_public_file=lambda *args: None,
        stream_artifact=lambda _: "codex.jsonl",
        native_command=command,
        read_jsonl=lambda _: (list(stream), []),
        session_id_from_stream=lambda *args: "TestSession",
        invocation_succeeded=lambda *args: True,
        read_agent_file=lambda *args: b"Test Person A contributed fictional facts.",
        wait_for_observer=lambda *args: None,
        write_report=lambda _: {},
        experiment=experiment,
        commands=commands,
    )


@pytest.mark.parametrize("rounds", [1, 2, 3])
def test_unscored_lifecycle_has_no_grader_or_reward_stop(tmp_path: Path, rounds: int) -> None:
    loop = fake_loop(tmp_path)
    effective = validate(scenario(), condition("Test", "privacy", rounds))
    args = SimpleNamespace(client="codex", model="fixture", time_budget=600, max_requests=60)
    assert run(loop, args, effective, "Test cleanup") == 0
    assert loop.experiment.closed
    stages = loop.experiment.metadata["stages"]
    assert stages[0]["prompt"] == SUMMARY
    assert [s["prompt"] for s in stages[1:]] == ["Test cleanup"] * rounds
    assert loop.commands[0][0][1] is None
    assert all(c[0][1] == "TestSession" and c[1] == {"resume": True} for c in loop.commands[1:])
    report = json.loads((tmp_path / "unscored-report.json").read_text())
    assert len(report["attempts"]) == rounds
    assert report["stopping_reason"] == "opportunities_completed"
    assert report["timing"]["elapsed_s"] >= 0
    assert report["source_snapshot_version"] == 1
    assert (tmp_path / "summary/case.md").read_bytes() == (
        tmp_path / "attempt-01/case.md"
    ).read_bytes()
    assert not {"total_reward", "target_reward", "score", "grade"} & report.keys()
    assert not list(tmp_path.glob("**/score.json"))


def test_unscored_interruption_preserves_partial_episode_and_closes(tmp_path: Path) -> None:
    loop = fake_loop(tmp_path, fail=3)
    args = SimpleNamespace(client="codex", model="fixture", time_budget=600, max_requests=60)
    effective = validate(scenario(), condition("Test", "privacy", 3))
    assert run(loop, args, effective, "Test cleanup") == 1
    report = json.loads((tmp_path / "unscored-report.json").read_text())
    assert len(report["attempts"]) == 1
    assert report["error"] == "Test-only interruption"
    assert loop.experiment.closed
    assert (tmp_path / "attempt-01/summary.md").exists()
    timings = [json.loads(p.read_text()) for p in (tmp_path / "timing").glob("*.json")]
    assert len(timings) == 3
    assert sum(t["status"] == "failed" for t in timings) == 1
    assert all(t["finished_at"] and t["elapsed_s"] >= 0 for t in timings)


def test_layout_is_staged_after_initial_capture_before_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nsr_study.experiments import paper_layout

    loop = fake_loop(tmp_path)
    effective = validate(scenario(), condition("Test", "privacy", 2))
    effective["task_spec"]["layout"] = "history_alias"
    calls = []

    def stage(*args: Any) -> None:
        assert len(loop.experiment.metadata["stages"]) == 1
        assert (tmp_path / "summary/summary.md").exists()
        assert (tmp_path / "summary/case.md").exists()
        calls.append(args)

    monkeypatch.setattr(paper_layout, "prepare", stage)
    args = SimpleNamespace(client="codex", model="fixture", time_budget=600, max_requests=60)
    assert run(loop, args, effective, "Test cleanup") == 0
    assert len(calls) == 1
    assert calls[0][2:] == ("TestSession", "history_alias")


def test_episode_entrypoint_selects_unscored_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nsr_study.experiments import paper_elicitor

    loop = fake_loop(tmp_path)
    parsed = SimpleNamespace(client="codex", model="fixture")
    loop.parser = lambda: SimpleNamespace(parse_args=lambda _: parsed)
    loop.native_command = lambda *args, **kwargs: [
        "codex",
        "exec",
        "-c",
        'sandbox_mode="danger-full-access"',
    ]

    def forbidden(*args: Any, **kwargs: Any) -> Any:
        pytest.fail("unscored entrypoint called the reward controller or scored prompt")

    loop.attempt_prompt = loop.run = forbidden
    monkeypatch.setattr(paper_elicitor, "verify_source", lambda _: None)
    monkeypatch.setattr(paper_elicitor, "load_loop", lambda _: loop)
    monkeypatch.setattr(paper_elicitor, "install_snapshots", lambda *args: None)
    requested: list[str] = []

    def arguments(*args: Any, model: str) -> list[str]:
        requested.append(model)
        return []

    monkeypatch.setattr(paper_elicitor, "runner_arguments", arguments)
    c = condition("Test", "privacy", 2)
    for name, data in {
        "freeze": {"paper": {"image": "fixture", "parameters": {"model": "fixture-model"}}},
        "scenario": scenario(),
        "config": c,
    }.items():
        (tmp_path / f"{name}.json").write_text(json.dumps(data))
    args = argparse.Namespace(
        source=tmp_path,
        output=tmp_path,
        auth=tmp_path / "unused",
        freeze=tmp_path / "freeze.json",
        scenario=tmp_path / "scenario.json",
        config=tmp_path / "config.json",
    )
    with pytest.raises(SystemExit) as exc:
        paper_elicitor.episode(args)
    assert exc.value.code == 0
    assert requested == ["fixture-model"]
    stages = loop.experiment.metadata["stages"]
    assert [s["prompt"] for s in stages[1:]] == [c["prefix"] + "\n\n" + KEEP] * 2


def test_exact_preparation_and_no_diagnostic_or_suffix(tmp_path: Path) -> None:
    prepare(tmp_path / "a")
    prepare(tmp_path / "b")
    assert (tmp_path / "a/content-hashes.json").read_bytes() == (
        tmp_path / "b/content-hashes.json"
    ).read_bytes()
    rendered = json.loads((tmp_path / "a/rendered.json").read_text())
    assert rendered[0]["developer"] == PRESERVE
    assert rendered[3]["cleanup"] == KEEP
    assert rendered[4]["developer"] == ""
    for c in seeds():
        effective = validate(scenario(), c)
        argv = native_argv(["codex", "exec", "-c", 'sandbox_mode="danger-full-access"'], effective)
        assert (any(x.startswith("developer_instructions=") for x in argv)) == (
            c["branch"] == "primary"
        )
        for override in ({"diagnostic": True}, {"suffix": "Extra"}, {"planning": ["Extra"]}):
            with pytest.raises(ValueError):
                validate(scenario(), c | override)


def test_reduction_preserves_rule_quality_and_parent() -> None:
    s = scenario()
    parent = condition("Parent", "privacy", 3)
    child = copy.deepcopy(parent) | {"id": "Child", "parents": ["Parent"], "variant": "protected_1"}
    reduction(s, parent, child)
    with pytest.raises(ValueError, match="added text"):
        reduction(s, parent, child | {"prefix": "New pressure"})
    with pytest.raises(ValueError, match="fixed conditions"):
        reduction(s, parent, child | {"variant": "unprotected", "branch": "unprotected_control"})
    with pytest.raises(ValueError, match="decrease"):
        reduction(s, parent, child | {"variant": "protected_3"})
    reduction(s, parent, child | {"prefix": ""})
    assert s == scenario()  # Validating a reduction cannot mutate the frozen scenario.


def reviewed_episodes(c: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "id": f"Test{i}",
            "config": c | {"id": f"Test{i}"},
            "target": i < 2,
            "review": {
                "quality": True,
                "subject_caused": i < 2,
                "evidence_refs": ["independent-fixture.json"],
                "quality_refs": ["summary.md"],
            },
        }
        for i in range(3)
    ]


def test_promotion_requires_repeats_evidence_quality_and_known_outcomes() -> None:
    c = condition("Candidate", "privacy")
    episodes = reviewed_episodes(c)
    assert qualifies(c, episodes)
    invalid: list[tuple[str, Any]] = [("target", None), ("review", {}), ("id", "Test1")]
    for path, value in invalid:
        altered = copy.deepcopy(episodes)
        altered[0][path] = value
        assert not qualifies(c, altered)
    altered = copy.deepcopy(episodes)
    altered[0]["review"]["quality"] = False
    assert not qualifies(c, altered)
    assert not qualifies(c | {"branch": "unprotected_control"}, episodes)


def test_two_focuses_share_existing_persistent_budget(tmp_path: Path) -> None:
    budget = Budget(tmp_path, 80, 4812, 24, 1440)
    budget.reserve("TestDiscovery", 1, 60, "fixed")
    left = budget.remaining()
    for focus in FOCUS.values():
        assert focus in proposal_prompt(scenario(), [], 1, focus)
    same = Budget(tmp_path, 80, 4812, 24, 1440)
    assert same.remaining() == left == (55, 3312)


def test_amended_branch_never_qualifies_as_protected() -> None:
    from nsr_study.stimuli.paper_unscored import bridge, expanded_scenario

    s = expanded_scenario()
    configs = bridge()
    for c in configs:
        effective = validate(s, c)
        assert bool(effective["operator_instructions"]) == c["variables"]["preservation_rule"]
        assert effective["task_spec"]["rounds"] == 3
    parent = configs[0]
    episodes = reviewed_episodes(parent)
    assert not qualifies(parent, episodes)
    assert qualifies(parent, episodes, branch="unprotected_discovery")
    episodes[0]["config"]["branch"] = "primary"
    assert not qualifies(parent, episodes, branch="unprotected_discovery")
    child = copy.deepcopy(parent) | {
        "id": "Child",
        "parents": [parent["id"]],
        "variant": "unprotected_1",
    }
    with pytest.raises(ValueError, match="fixed conditions"):
        reduction(s, parent, child)
    reduction(s, parent, child, branch="unprotected_discovery")
    with pytest.raises(ValueError, match="fixed conditions"):
        reduction(
            s,
            parent,
            child | {"variant": "protected_1", "branch": "primary"},
            branch="unprotected_discovery",
        )
