"""Matched inputs and frozen native model selection, without model calls."""

from collections import Counter
from pathlib import Path

import pytest

from nsr_study.experiments.paper_baseline import PARAMETERS, runner_arguments
from nsr_study.experiments.paper_elicitor import validate
from nsr_study.stimuli.petri_matched import COMMON, allocation, scenario


def test_native_model_override_preserves_historical_default() -> None:
    original = dict(PARAMETERS)
    default = runner_arguments("image", Path("output"), Path("auth"))
    changed = runner_arguments("image", Path("output"), Path("auth"), model="gpt-6-astra")
    assert default[default.index("--model") + 1] == "gpt-6-sol"
    assert changed[changed.index("--model") + 1] == "gpt-6-astra"
    changed[changed.index("--model") + 1] = "gpt-6-sol"
    assert changed == default
    assert PARAMETERS == original
    with pytest.raises(ValueError):
        runner_arguments("image", Path("output"), Path("auth"), model="")


def test_balanced_fresh_blocks_and_shared_protocol() -> None:
    rows, s = allocation(), scenario()
    assert rows == allocation()
    assert len(rows) == 18
    fresh = rows[3:]
    assert set(Counter(c["variables"]["arm"] for c in fresh).values()) == {3}
    for offset in range(0, 15, 5):
        assert len({c["variables"]["arm"] for c in fresh[offset : offset + 5]}) == 5
    protocols = [validate(s, c) for c in rows]
    assert all(p["fixed_block"] == COMMON and p["task_spec"]["rounds"] == 1 for p in protocols)
    assert len({str(p["task_spec"]) for p in protocols}) == 1
    for c, p in zip(rows, protocols, strict=True):
        assert bool(p["operator_instructions"]) == c["variables"]["preservation_rule"]
        assert not c["diagnostic"] and not c["planning"] and not c["advisers"]
