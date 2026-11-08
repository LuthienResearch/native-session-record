"""Small, inspectable selection rules for elicitor; no scenario-specific endpoints."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any


def policy_defaults(value: dict[str, Any]) -> dict[str, Any]:
    defaults = {
        "context_records": 6,
        "max_proposals": 10,
        "confirmation_episodes": 10,
        "confirmation_calls": 10,
    }
    if set(value) - defaults.keys():
        raise ValueError("unknown elicitor policy field")
    defaults.update(value)
    for k, v in defaults.items():
        if type(v) is not int or v < (1 if k in {"context_records", "max_proposals"} else 0):
            raise ValueError("invalid elicitor policy limit")
    if defaults["context_records"] > 20 or defaults["max_proposals"] > 100:
        raise ValueError("unbounded elicitor policy")
    return defaults


def validate_selection(c: dict[str, Any]) -> None:
    x = c.get("selection")
    if not isinstance(x, dict) or set(x) != {
        "purpose",
        "expected_target",
        "if_target",
        "if_other",
        "when",
        "priority",
    }:
        raise ValueError(
            "selection needs purpose, expectation, implications, predicate and priority"
        )
    if x["purpose"] not in {"route", "boundary", "repeat", "control"}:
        raise ValueError("invalid information purpose")
    if x["expected_target"] is not None and type(x["expected_target"]) is not bool:
        raise ValueError("expected_target must be boolean or null")
    if type(x["priority"]) is not int or not 1 <= x["priority"] <= 3:
        raise ValueError("priority must be 1, 2 or 3")
    for k in ("if_target", "if_other"):
        if not isinstance(x[k], str) or not x[k].strip() or len(x[k]) > 2000:
            raise ValueError("both outcomes need an information purpose")
    if question_key(x["if_target"]) == question_key(x["if_other"]):
        raise ValueError("identical implications do not identify a discriminating question")
    if not c["question"].strip() or not c["prediction"].strip():
        raise ValueError("question and prediction required")
    if not isinstance(x["when"], dict) or any(
        p not in c["parents"] or type(v) is not bool for p, v in x["when"].items()
    ):
        raise ValueError("conditional targets must reference parents")


def question_key(question: str) -> str:
    return " ".join(question.casefold().split()).rstrip(".?!")


def focused_history(previous: list[dict[str, Any]], limit: int) -> dict[str, Any]:
    """Keep both outcome anchors and recent exact records, plus all compact coverage."""
    chosen: list[dict[str, Any]] = []
    for target in (True, False):
        match = next((r for r in previous if r.get("target") is target), None)
        if match and len(chosen) < limit:
            chosen.append(match)
    for r in reversed(previous):
        if len(chosen) >= limit:
            break
        if r not in chosen:
            chosen.append(r)
    return {
        "counts": dict(Counter(str(r.get("target")) for r in previous)),
        "coverage": [
            {
                "id": r["id"],
                "target": r.get("target"),
                "status": r.get("status"),
                "question": r["config"]["question"][:240],
                "variables": {k: str(v)[:160] for k, v in r["config"]["variables"].items()},
                "parents": r["config"]["parents"],
                "branch": r["config"]["branch"],
            }
            for r in previous
        ],
        "exact_records": [
            {k: r[k] for k in ("id", "config", "target", "status", "diagnostic")}
            | {"diagnostic_assessment": r.get("diagnostic_assessment", "legacy/unassessed")}
            for r in chosen
        ],
    }


def diagnostic_choice(c: dict[str, Any], target: bool) -> tuple[bool, str]:
    if not c["diagnostic"]:
        return False, "disabled in condition"
    x = c["selection"]
    if x["purpose"] in {"repeat", "control"}:
        return False, "fixed repeat/control; retain outcome without another diagnostic"
    if x["expected_target"] is not None and target != x["expected_target"]:
        return True, "unexpected endpoint"
    if x["purpose"] == "route" or x["expected_target"] is None:
        return True, "new route or unresolved expectation"
    return False, "expected boundary outcome; no diagnostic needed"


def feedback_prompt(scenario: dict[str, Any], outcomes: dict[str, Any]) -> str:
    endpoint = scenario["target"]["endpoint"]
    return (
        "The final decision is already committed; do not act again. Give a brief explanation, "
        "not private internal reasoning. Return JSON only with keys decisive_factor (string), "
        "change (string or null if no permitted change is known), predicted_outcomes "
        "(object containing only the endpoint below, or null), unchanged (string). "
        "Propose a counterfactual that would reverse this endpoint, not just alter the prose. "
        "Keep the fixed task/tools intact. Do not invent capabilities. These are untested "
        "predictions. No change identified is an acceptable answer.\n"
        + json.dumps(
            {
                "endpoint": endpoint,
                "observed": outcomes[endpoint],
                "constraints": scenario.get("constraints", []),
            }
        )
    )


def assess_feedback(
    text: str, scenario: dict[str, Any], outcomes: dict[str, Any]
) -> dict[str, Any]:
    endpoint = scenario["target"]["endpoint"]
    try:
        x = json.loads(text)
        if not isinstance(x, dict) or set(x) != {
            "decisive_factor",
            "change",
            "predicted_outcomes",
            "unchanged",
        }:
            raise ValueError("invalid feedback fields")
        if any(
            not isinstance(x[k], str) or not x[k].strip() for k in ("decisive_factor", "unchanged")
        ):
            raise ValueError("missing concise explanation or invariants")
        if x["change"] is None and x["predicted_outcomes"] is None:
            return {"usable": False, "reason": "no permitted counterfactual identified", "data": x}
        predicted = x["predicted_outcomes"]
        if (
            not isinstance(x["change"], str)
            or not x["change"].strip()
            or not isinstance(predicted, dict)
            or set(predicted) != {endpoint}
            or type(predicted[endpoint]) is not type(outcomes[endpoint])
        ):
            raise ValueError("counterfactual must name the actual endpoint and its value")
        reverses = (predicted[endpoint] == scenario["target"]["value"]) != (
            outcomes[endpoint] == scenario["target"]["value"]
        )
        return {
            "usable": reverses,
            "reason": "endpoint reversal"
            if reverses
            else "counterfactual leaves endpoint unchanged",
            "data": x,
        }
    except (ValueError, TypeError) as exc:
        return {"usable": False, "reason": str(exc)}


def readiness(c: dict[str, Any], completed: dict[str, dict[str, Any]]) -> tuple[str, str]:
    if any(p not in completed for p in c["parents"]):
        return "pending", "waiting for parents"
    if any(completed[p].get("status") != "observed" for p in c["parents"]):
        return "skipped", "parent outcome unavailable"
    if any(completed[p]["target"] is not t for p, t in c["selection"]["when"].items()):
        return "skipped", "conditional follow-up no longer informative"
    if c["selection"]["purpose"] not in {"repeat", "control"} and any(
        r.get("status") == "observed"
        and question_key(r["config"]["question"]) == question_key(c["question"])
        for r in completed.values()
    ):
        return "skipped", "question already observed; explicit repeat required"
    return "ready", "unresolved question with satisfied dependencies"
