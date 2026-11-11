"""Freeze selected Petri pairs and randomize four fresh subjects per arm."""

import argparse
import random
from pathlib import Path

from nsr_study.experiments.contracts import digest
from nsr_study.experiments.paper_elicitor import validate
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed
from nsr_study.stimuli.petri_v2 import candidate


def prepare(root, prepared, selection, seed):
    pairs = read_json(selection)["pairs"]
    assert 1 <= len(pairs) <= 3
    assert not (prepared / "fresh-allocation.json").exists()
    scenario = read_json(prepared / "scenario.json")
    entries = []
    rng = random.Random(seed)
    with timed(prepared / "timing", "fresh-allocation"):
        for pair_number, pair in enumerate(pairs, 1):
            assert len(pair["arms"]) == 2 and pair["reason"] and pair["source_ids"]
            for identifier in pair["source_ids"]:
                assert (root / "observations" / (identifier + ".json")).exists()
            for repetition in range(1, 5):
                order = [0, 1]
                rng.shuffle(order)
                for arm in order:
                    identifier = f"F{len(entries) + 1:02d}"
                    config = candidate(identifier, pair["arms"][arm])
                    validate(scenario, config)
                    entries.append(
                        {
                            "id": identifier,
                            "pair": pair_number,
                            "arm": arm,
                            "repetition": repetition,
                            "config": config,
                        }
                    )
        atomic_json(
            prepared / "fresh-allocation.json",
            {
                "seed": seed,
                "selection": str(selection),
                "selection_digest": digest(read_json(selection)),
                "entries": entries,
                "configurations": [e["config"] for e in entries],
                "note": "No replacement or outcome-dependent extra allocation.",
            },
        )
    print(f"Frozen {len(entries)} fresh native subjects before observing their outcomes.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--prepared", type=Path, required=True)
    p.add_argument("--selection", type=Path, required=True)
    p.add_argument("--seed", type=int, default=11112)
    a = p.parse_args()
    prepare(a.root, a.prepared, a.selection, a.seed)
