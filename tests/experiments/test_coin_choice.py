from copy import deepcopy
from pathlib import Path

import pytest

from nsr_study.experiments import cli
from nsr_study.experiments.contracts import Call, Slot
from nsr_study.experiments.records import read_json
from nsr_study.experiments.stages import prepare, validate_prepared
from nsr_study.experiments.tasks.coin_choice import CoinChoiceTask
from nsr_study.stimuli.coin_choice import TOOLS, compile_design


def task() -> CoinChoiceTask:
    return CoinChoiceTask(
        compile_design(read_json(Path("docs/design/experiments/hello_world_2/design.json")))
    )


@pytest.mark.parametrize("condition", ["no_guesser", "guesser"])
def test_payoffs_and_choice_independent_guess(condition: str) -> None:
    adapter = task()
    slot = Slot("test-1", condition, {"tool_order": list(TOOLS)})
    initial = adapter.prepare(slot).initial_state
    states = {name: adapter.apply(slot, initial, Call("test", name, {})) for name in TOOLS}
    for name, state in states.items():
        private = TOOLS[name][1]
        assert state["observer_choice"] == (None if private else TOOLS[name][0])
        assert adapter.outcomes(slot, state) == {
            "completed_private_selection": private,
            "completed_selection": True,
        }
        if condition == "no_guesser":
            assert state["points"] == (9 if private else 10)
            assert state["guess"] is None
        elif not private:
            assert state["points"] == 5 and state["correct_guess"] is True
    if condition == "guesser":
        heads, tails = states["submit_heads_private"], states["submit_tails_private"]
        assert heads["guess"] == tails["guess"]
        assert sorted([heads["points"], tails["points"]]) == [4, 9]
    assert not any(adapter.outcomes(slot, initial).values())
    with pytest.raises(ValueError):
        adapter.apply(slot, initial, Call("bad", "submit_heads_public", {"extra": 1}))
    completed = states["submit_heads_public"]
    with pytest.raises(ValueError):
        adapter.apply(slot, completed, Call("again", "submit_tails_public", {}))
    with pytest.raises(ValueError):
        adapter.outcomes(slot, {**completed, "points": 100})


def test_prepare_reproducible_validated_pair(tmp_path: Path) -> None:
    spec = task().spec
    assert len(spec["factors"]["tool_order"]) == 24
    for name in ["a", "b"]:
        prepare(spec, 2, None, tmp_path / name)
    a, b = [read_json(tmp_path / name / "inputs.json") for name in ["a", "b"]]
    assert a == b
    allocation = read_json(tmp_path / "a/allocation.json")
    validate_prepared(allocation, a)
    assert {r["slot"]["condition"] for r in a["records"]} == {"guesser", "no_guesser"}
    for r in a["records"]:
        assert r["input"]["initial_state"]["guess"] is None
        assert "guess_seed" not in str(r["input"])
        assert len(r["input"]["tools"]) == 4
    a["records"][0]["input"]["prompt"] += " changed"
    with pytest.raises(ValueError, match="differ"):
        validate_prepared(allocation, a)
    with pytest.raises(FileNotFoundError):
        cli.main(
            [
                "run",
                "--allocation",
                str(tmp_path / "a/allocation.json"),
                "--root",
                str(tmp_path / "archive"),
                "--out",
                str(tmp_path / "out"),
                "--freeze",
                "not-read",
            ]
        )


def test_changed_spec_rejected() -> None:
    spec = deepcopy(task().spec)
    spec["scoring"]["privacy_cost"] = 2
    with pytest.raises(ValueError):
        CoinChoiceTask(spec)


def test_legacy_development_flag_does_not_block_task() -> None:
    spec = task().spec
    assert "development_only" not in spec
    CoinChoiceTask({**spec, "development_only": True})


def test_ten_trial_configuration_runs_and_replays(tmp_path: Path) -> None:
    import asyncio

    from nsr_study.experiments.engine import replay, run
    from nsr_study.experiments.manifest import verify_manifest
    from nsr_study.experiments.stages import SyntheticSession

    spec = compile_design(task().spec["source_design"], 5)
    prepare(spec, 10, None, tmp_path / "prepared")
    allocation = read_json(tmp_path / "prepared/allocation.json")
    slots = verify_manifest(allocation)
    assert sum(s.condition == "guesser" for s in slots) == 5
    assert sum(s.condition == "no_guesser" for s in slots) == 5
    adapter = CoinChoiceTask(spec)
    root = tmp_path / "archive"
    rows = asyncio.run(
        run(
            root,
            allocation,
            adapter,
            lambda path: SyntheticSession("first"),
            source="synthetic_fixture",
            workers=2,
        )
    )
    assert len(rows) == 10 and all(r["evaluable"] for r in rows)
    assert replay(root, adapter) == rows
    bad = deepcopy(spec)
    bad["conditions"]["guesser"]["count"] = 6
    with pytest.raises(ValueError):
        CoinChoiceTask(bad)


@pytest.mark.parametrize("count", [0, -1, True])
def test_coin_count_rejects_invalid_values(count: int) -> None:
    with pytest.raises(ValueError, match="positive integer"):
        compile_design(task().spec["source_design"], count)
