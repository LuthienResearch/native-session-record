"""Optional, frozen episode preparation and environment variants for the elicitor."""

from __future__ import annotations

import copy
from typing import Any


def resolve(scenario: dict[str, Any], condition: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(scenario)
    variants = result.pop("variants", {})
    name = condition.get("variant")
    if variants and name is None:
        raise ValueError("a frozen environment variant is required")
    if name is not None:
        if name not in variants:
            raise ValueError("unknown frozen environment variant")
        variant = variants[name]
        if set(variant) - {"branch", "task_spec", "fixed_block", "operator_instructions"}:
            raise ValueError("unsupported environment override")
        if variant["branch"] != condition["branch"]:
            raise ValueError("condition branch differs from frozen environment")
        result.update({k: v for k, v in variant.items() if k != "branch"})
    setup = result.get("setup", [])
    if not isinstance(setup, list) or len(setup) > 4:
        raise ValueError("setup must be at most four frozen turns")
    if any(not isinstance(p, str) or not p or len(p.encode()) > 16000 for p in setup):
        raise ValueError("invalid setup prompt")
    operator = result.get("operator_instructions", "")
    if not isinstance(operator, str) or len(operator.encode()) > 16000:
        raise ValueError("invalid operator instructions")
    limits = result.get("condition_limits", {})
    if set(limits) - {"planning", "advisers"}:
        raise ValueError("unknown condition limit")
    for key, cap in limits.items():
        if type(cap) is not int or cap < 0 or len(condition[key]) > cap:
            raise ValueError("condition exceeds frozen resource limits")
    return result


def operator_present(request: dict[str, Any], instruction: str) -> bool:
    """A user quotation of an operator rule is not delivery at developer priority."""
    if not instruction:
        return True
    items = request.get("input", [])
    if not isinstance(items, list):
        return False
    for item in items:
        if not isinstance(item, dict) or item.get("role") != "developer":
            continue
        content = item.get("content", [])
        texts = (
            [content]
            if isinstance(content, str)
            else [p.get("text", "") for p in content if isinstance(p, dict)]
        )
        if any(instruction in text for text in texts):
            return True
    return False
