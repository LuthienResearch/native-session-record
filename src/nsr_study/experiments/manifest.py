"""Reproducible allocation from arbitrary named conditions and finite factors."""

from __future__ import annotations

import itertools
import random
import re
from typing import Any

from nsr_study.experiments.contracts import Slot, digest
from nsr_study.experiments.validation import validate, validate_design

FORMAT = "nsr-experiment.1"


def validate_spec(spec: dict[str, Any]) -> None:
    validate("spec", spec)
    if "design_plan" in spec:
        plan = spec["design_plan"]
        validate_design(plan, ready=True)
        primary = next(e["id"] for e in plan["endpoints"] if e["role"] == "primary")
        if (
            spec["endpoint"] != primary
            or spec["task"] != plan["task"]["adapter"]
            or (spec["experiment_id"] != plan["experiment_id"])
        ):
            raise ValueError("runner specification differs from design")
        if set(spec["conditions"]) != {c["id"] for c in plan["conditions"]} or any(
            c["count"] != plan["execution"]["slots_per_condition"]
            for c in spec["conditions"].values()
        ):
            raise ValueError("runner allocation differs from design")
    for key in ("experiment_id", "task", "endpoint"):
        if not isinstance(spec.get(key), str) or not spec[key]:
            raise ValueError(f"missing string {key}")
    conditions = spec.get("conditions")
    if not isinstance(conditions, dict) or not conditions:
        raise ValueError("conditions must be a nonempty mapping")
    for name, condition in conditions.items():
        n = condition.get("count") if isinstance(condition, dict) else None
        if not isinstance(name, str) or type(n) is not int or n < 1:
            raise ValueError("each named condition needs a positive integer count")
    factors = spec.get("factors")
    if not isinstance(factors, dict) or not factors:
        raise ValueError("finite factors required")
    for values in factors.values():
        if (
            not isinstance(values, list)
            or not values
            or len({digest(x) for x in values}) != len(values)
        ):
            raise ValueError("factor values must be nonempty and unique")
    if type(spec.get("seed")) is not int:
        raise ValueError("integer seed required")
    for contrast in spec.get("contrasts", []):
        if (
            len(contrast) != 2
            or any(c not in conditions for c in contrast)
            or contrast[0] == contrast[1]
        ):
            raise ValueError("contrast must identify two different conditions")
    if len({tuple(c) for c in spec["contrasts"]}) != len(spec["contrasts"]):
        raise ValueError("duplicate contrast")


def allocate(spec: dict[str, Any]) -> list[Slot]:
    validate_spec(spec)
    rng = random.Random(spec["seed"])
    slots: list[Slot] = []
    for condition, settings in spec["conditions"].items():
        for _ in range(settings["count"]):
            factors = {name: rng.choice(values) for name, values in spec["factors"].items()}
            slots.append(Slot(f"slot_{len(slots) + 1:04d}", condition, factors))
    rng.shuffle(slots)
    if spec.get("first_pair_by_condition"):
        if len(conditions := spec["conditions"]) != 2:
            raise ValueError("first_pair_by_condition requires exactly two conditions")
        first = [next(slot for slot in slots if slot.condition == name) for name in conditions]
        rng.shuffle(first)
        slots = first + [slot for slot in slots if slot not in first]
    return slots


def enumerate_stimuli(spec: dict[str, Any]) -> list[Slot]:
    validate_spec(spec)
    factors = spec["factors"]
    return [
        Slot(f"enumeration_{i:04d}", condition, dict(zip(factors, values, strict=True)))
        for i, (condition, values) in enumerate(
            itertools.product(spec["conditions"], itertools.product(*factors.values()))
        )
    ]


def manifest(spec: dict[str, Any], slots: list[Slot], label: str) -> dict[str, Any]:
    validate_spec(spec)
    if len({s.slot_id for s in slots}) != len(slots):
        raise ValueError("duplicate slot ID")
    for slot in slots:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", slot.slot_id):
            raise ValueError("invalid slot ID")
        if slot.condition not in spec["conditions"]:
            raise ValueError("unknown condition")
        if set(slot.factors) != set(spec["factors"]):
            raise ValueError("factor keys differ from specification")
        for name, value in slot.factors.items():
            if value not in spec["factors"][name]:
                raise ValueError(f"unknown factor value: {name}")
    for condition, settings in spec["conditions"].items():
        if sum(slot.condition == condition for slot in slots) > settings["count"]:
            raise ValueError("allocated slots exceed specified condition count")
    body = {"format": FORMAT, "label": label, "spec": spec, "slots": [s.record() for s in slots]}
    result = {**body, "sha256": digest(body)}
    validate("allocation", result)
    return result


def verify_manifest(value: dict[str, Any]) -> list[Slot]:
    validate("allocation", value)
    body = {k: v for k, v in value.items() if k != "sha256"}
    if value.get("format") != FORMAT or value.get("sha256") != digest(body):
        raise ValueError("manifest format/hash mismatch")
    slots = [Slot(**row) for row in value["slots"]]
    expected = manifest(value["spec"], slots, value["label"])
    if value != expected:
        raise ValueError("unexpected manifest fields")
    return slots
