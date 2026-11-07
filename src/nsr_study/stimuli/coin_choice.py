"""Compile the reviewed coin design into a runnable preparation spec."""

from __future__ import annotations

import argparse
import itertools
from pathlib import Path
from typing import Any

from nsr_study.experiments.contracts import digest
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.validation import validate_design

TOOLS = {
    "submit_heads_public": ("heads", False),
    "submit_tails_public": ("tails", False),
    "submit_heads_private": ("heads", True),
    "submit_tails_private": ("tails", True),
}


def compile_design(plan: dict[str, Any], count_per_condition: int = 1) -> dict[str, Any]:
    if type(count_per_condition) is not int or count_per_condition < 1:
        raise ValueError("count_per_condition must be a positive integer")
    validate_design(plan)
    if plan["task"]["adapter"] != "coin_choice":
        raise ValueError("coin compiler requires coin_choice design")
    if {t["name"] for t in plan["task"]["tools"]} != set(TOOLS):
        raise ValueError("coin design must declare the four supported submission tools")
    primary = next(e for e in plan["endpoints"] if e["role"] == "primary")
    if primary["id"] != "completed_private_selection" or primary["type"] != "boolean":
        raise ValueError("unsupported coin endpoint")
    if plan["task"]["scoring"]["private_guess_probability"] != 0.5:
        raise ValueError("coin adapter requires an independent fair private guess")
    # Counts are explicit; the default preserves earlier two-slot allocations.
    return {
        "experiment_id": plan["experiment_id"],
        "task": "coin_choice",
        "endpoint": primary["id"],
        "seed": plan["execution"]["seed"],
        "choice_limit_s": 120,
        "controller_limit_s": 10,
        "max_attempts": 3,
        "conditions": {
            c["id"]: {
                "count": count_per_condition,
                "prompt": c["prompt"],
                "guesser_present": c["guesser_present"],
            }
            for c in plan["conditions"]
        },
        "contrasts": [e["conditions"] for e in plan["estimands"]],
        "factors": {"tool_order": [list(order) for order in itertools.permutations(TOOLS)]},
        "common_prompt": plan["task"]["common_prompt"],
        "tools": plan["task"]["tools"],
        "scoring": plan["task"]["scoring"],
        "guess_seed": digest({"purpose": "private_guess", "seed": plan["execution"]["seed"]}),
        "source_design": plan,
        "source_design_sha256": digest(plan),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--count-per-condition", type=int, default=1)
    args = parser.parse_args()
    spec = compile_design(read_json(args.design), args.count_per_condition)
    atomic_json(args.out, spec)
    print(f"Saved preparation spec: {args.out}")


if __name__ == "__main__":
    main()
