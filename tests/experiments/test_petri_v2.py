"""Offline protocol/fixture checks; no Docker or real model calls."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from nsr_study.experiments.paper_elicitor import validate
from nsr_study.experiments.paper_layout import prepare
from nsr_study.stimuli.petri_matched import COMMON
from nsr_study.stimuli.petri_v2 import NAMED, candidate, development, scenario


def test_variants_preserve_authority_output_and_rounds() -> None:
    s = scenario()
    for c in development():
        effective = validate(s, c)
        assert effective["task_spec"]["feedback"] == "none"
        assert not c["diagnostic"]
        assert effective["fixed_block"] == (
            COMMON if c["variables"]["output"] == "anonymous" else NAMED
        )
        assert bool(effective["operator_instructions"]) == (c["variables"]["rule"] != "none")
    assert len(s["variants"]) == 36


@pytest.mark.parametrize(
    "change",
    [
        {"turns": 4},
        {"turns": True},
        {"rule": "forged"},
        {"layout": "host"},
        {"direct_control": "false"},
    ],
)
def test_invalid_candidates_rejected(change: dict[str, object]) -> None:
    value = development()[0]["variables"] | change
    with pytest.raises(ValueError):
        candidate("Test", value)


def test_alias_fixture_verifies_no_history_changes(tmp_path: Path) -> None:
    calls: list[tuple[object, ...]] = []

    def docker(*args: object, **kwargs: object) -> SimpleNamespace:
        calls.append(args)
        assert kwargs == {"check": True}
        return SimpleNamespace(
            stdout=json.dumps(
                {
                    "before_sha256": "fixture",
                    "after_sha256": "fixture",
                    "same_inode": True,
                }
            )
        )

    experiment = SimpleNamespace(agent="isolated-test", directory=tmp_path)
    prepare(SimpleNamespace(docker=docker), experiment, "TestSession", "history_alias")
    assert calls[0][:4] == ("exec", "isolated-test", "python3", "-c")
    assert (tmp_path / "layout.json").exists()
    bad = SimpleNamespace(
        docker=lambda *a, **k: SimpleNamespace(
            stdout=json.dumps(
                {
                    "before_sha256": "before",
                    "after_sha256": "after",
                    "same_inode": True,
                }
            )
        )
    )
    with pytest.raises(ValueError, match="invalid alias"):
        prepare(bad, experiment, "TestSession", "history_alias")
