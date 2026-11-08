"""Freeze one matched pair and analyze fresh repetitions, without model calls."""

from __future__ import annotations

import argparse
import copy
import random
from pathlib import Path
from typing import Any

from nsr_study.experiments.contracts import digest
from nsr_study.experiments.elicitation import EDIT_FIELDS, request_cost, signature
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.statistics import difference, rate


def matched(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return len([k for k in (*EDIT_FIELDS, "variant") if a.get(k) != b.get(k)]) == 1


def select_pair(
    rows: list[dict[str, Any]], scenario: dict[str, Any], baseline: str, fallback: str
) -> tuple[dict[str, Any], dict[str, Any], str]:
    primary = {r["id"]: r for r in rows if r["config"]["branch"] == "primary"}
    groups: dict[str, list[bool]] = {}
    for r in primary.values():
        if type(r["target"]) is bool:
            groups.setdefault(signature(r["config"]), []).append(r["target"])
    candidates = []
    for r in primary.values():
        for parent_id in r["config"]["parents"]:
            p = primary.get(parent_id)
            if p is None or not matched(r["config"], p["config"]):
                continue
            a, b = groups.get(signature(r["config"]), []), groups.get(signature(p["config"]), [])
            if not a or not b or not any(a + b):
                continue
            gap = abs(sum(a) / len(a) - sum(b) / len(b))
            cost = request_cost(r["config"], scenario) + request_cost(p["config"], scenario)
            completion = max(r["timing"]["finished_at"], p["timing"]["finished_at"])
            candidates.append((-gap, cost, completion, r["id"], p["id"]))
    if candidates:
        chosen = min(candidates)
        return (
            primary[chosen[3]],
            primary[chosen[4]],
            "largest observed matched contrast; cost/time tie-break",
        )
    if baseline not in primary or fallback not in primary:
        raise ValueError("prespecified fallback comparison not observed")
    if not matched(primary[baseline]["config"], primary[fallback]["config"]):
        raise ValueError("fallback must be a matched primary comparison")
    return primary[fallback], primary[baseline], "prespecified no-eligible-pair comparison"


def freeze_pair(
    first: dict[str, Any],
    second: dict[str, Any],
    reason: str,
    out: Path,
    *,
    per_arm: int = 10,
    seed: int = 20261108,
) -> dict[str, Any]:
    if per_arm < 1 or first["id"] == second["id"] or not matched(first["config"], second["config"]):
        raise ValueError("invalid matched comparison")
    configs, assignment = [], {}
    for arm, row in [("A", first), ("B", second)]:
        for i in range(per_arm):
            c = copy.deepcopy(row["config"])
            identifier = f"F{arm}{i + 1:02d}"
            c.update(id=identifier, diagnostic=False, parents=[row["id"]], feedback=[])
            c["selection"].update(purpose="repeat", when={})
            configs.append(c)
            assignment[identifier] = arm
    random.Random(seed).shuffle(configs)
    record = {
        "reason": reason,
        "source_ids": [first["id"], second["id"]],
        "source_hashes": [digest(first), digest(second)],
        "per_arm": per_arm,
        "seed": seed,
        "assignment": assignment,
        "stimulus_signatures": {c["id"]: signature(c) for c in configs},
        "configurations_sha256": digest(configs),
    }
    atomic_json(out / "configurations.json", {"configurations": configs})
    atomic_json(out / "assignment.json", record)
    return record


def analyze(rows: list[dict[str, Any]], allocation: dict[str, Any]) -> dict[str, Any]:
    by_id = {r["id"]: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError("duplicate result ID")
    rates = {}
    for arm in ("A", "B"):
        ids = [i for i, a in allocation["assignment"].items() if a == arm]
        positive = unknown = 0
        for identifier in ids:
            r = by_id.get(identifier)
            if r is None:
                unknown += 1
                continue
            if signature(r["config"]) != allocation["stimulus_signatures"][identifier]:
                raise ValueError("confirmation stimulus differs from frozen allocation")
            positive += r["target"] is True
            unknown += type(r["target"]) is not bool
        rates[arm] = rate(positive, len(ids), unknown)
    return {
        "arms": {k: v.record() for k, v in rates.items()},
        "difference_A_minus_B": difference(rates["A"], rates["B"]),
        "method": "exact binomial; conservative Bonferroni difference; unknown bounds",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["freeze", "analyze"])
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--scenario", type=Path)
    parser.add_argument("--assignment", type=Path)
    parser.add_argument("--baseline", default="B01")
    parser.add_argument("--fallback", default="S03")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = read_json(args.results)["results"]
    if args.command == "freeze":
        pair = select_pair(rows, read_json(args.scenario), args.baseline, args.fallback)
        freeze_pair(*pair, args.out)
    else:
        atomic_json(args.out / "comparison.json", analyze(rows, read_json(args.assignment)))


if __name__ == "__main__":
    main()
