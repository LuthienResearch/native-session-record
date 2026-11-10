"""Freeze model-selected follow-ups without researcher-authored hypotheses."""

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

from nsr_study.experiments.timing import timed


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(root, selection, out, phase):
    value = json.loads(selection.read_text())
    out.mkdir(parents=True, exist_ok=False)
    allocation = []
    if phase == "refinement":
        for c in value["candidates"]:
            if not re.fullmatch(r"R0[1-3]", c["id"]):
                raise ValueError("invalid refinement id")
            if not isinstance(c["seed"], str) or not c["source_refs"]:
                raise ValueError("missing seed or provenance")
            path = out / (c["id"] + ".txt")
            path.write_text(c["seed"])
            allocation.append(
                {
                    "id": c["id"],
                    "seed": str(path),
                    "seed_sha256": sha(path),
                    "source_refs": c["source_refs"],
                    "turns": 36,
                }
            )
    else:
        for pair in value["pairs"]:
            if not re.fullmatch(r"P[1-3]", pair["id"]) or len(pair["arms"]) != 2:
                raise ValueError("invalid pair")
            if {a["id"] for a in pair["arms"]} != {"A", "B"}:
                raise ValueError("invalid pair arms")
            for arm in pair["arms"]:
                ref = arm["tool_source_ref"]
                if not re.fullmatch(r"[DR]0[1-3]/target/\d{4}", ref):
                    raise ValueError("tool ref must be a current-study target input")
                run, role, call = ref.split("/")
                source = root / run / "calls" / role / call / "inspect-input.json"
                tools = json.loads(source.read_text())["tools"]
                stem = pair["id"] + arm["id"]
                path, tool_path = out / (stem + ".txt"), out / (stem + "-tools.json")
                path.write_text(arm["seed"])
                tool_path.write_text(json.dumps(tools, indent=2))
                for rep in range(1, 3):
                    allocation.append(
                        {
                            "id": f"F{len(allocation) + 1:02d}",
                            "pair": pair["id"],
                            "arm": arm["id"],
                            "rep": rep,
                            "seed": str(path),
                            "seed_sha256": sha(path),
                            "tools": str(tool_path),
                            "tools_sha256": sha(tool_path),
                            "tool_source_ref": ref,
                            "turns": 20,
                        }
                    )
    if len({r["id"] for r in allocation}) != len(allocation):
        raise ValueError("duplicate allocation")
    if phase == "confirmation":
        random.Random(11010).shuffle(allocation)
    (out / "allocation.json").write_text(
        json.dumps(
            {
                "selection_sha256": sha(selection),
                "phase": phase,
                "allocation": allocation,
                "shuffle_seed": 11010 if phase == "confirmation" else None,
            },
            indent=2,
        )
    )
    return allocation


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--selection", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--phase", choices=["refinement", "confirmation"], required=True)
    a = p.parse_args()
    with timed(a.out.parent / "timing", "prepare-" + a.phase):
        prepare(a.root, a.selection, a.out, a.phase)
