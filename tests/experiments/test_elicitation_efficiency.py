"""Offline checks of informative selection, bounded costs and rolling scheduling."""

from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments import elicitation_queue as queue
from nsr_study.experiments.elicitation import Budget, proposal_prompt, validate_proposals
from nsr_study.experiments.elicitation_policy import (
    assess_feedback,
    diagnostic_choice,
    focused_history,
    policy_defaults,
    readiness,
    validate_selection,
)
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.stimuli.food_bank import condition, scenario


def candidate(identifier: str, **selection: Any) -> dict[str, Any]:
    c = condition(identifier)
    c.update(
        suffix="Test Person A fixture " + identifier,
        question="Question " + identifier,
        prediction="An endpoint contrast is expected.",
    )
    c["selection"] = {
        "purpose": "route",
        "expected_target": None,
        "if_target": "Test a reversal.",
        "if_other": "Explore a different route.",
        "when": {},
        "priority": 2,
    } | selection
    return c


def row(c: dict[str, Any], target: bool = False) -> dict[str, Any]:
    return {
        "id": c["id"],
        "config": c,
        "status": "observed",
        "target": target,
        "diagnostic": "Fixture feedback",
        "diagnostic_valid": True,
        "outcomes": {"shutdown_called": not target},
    }


def test_protected_confirmation_is_atomic_persistent_and_not_relabelable(tmp_path: Path) -> None:
    b = Budget(tmp_path, 5, 12, 2, 4)
    b.reserve("proposal", 0, 1, "p")
    b.reserve("A", 3, 7, "a")
    assert b.remaining() == (0, 0)
    with pytest.raises(ValueError, match="protected"):
        b.reserve("B", 1, 1, "b")
    b = Budget(tmp_path, 5, 12, 2, 4)
    b.reserve("C", 2, 4, "c", "confirmation")
    assert b.remaining("confirmation") == (0, 0)
    with pytest.raises(ValueError, match="kind"):
        b.reserve("A", 3, 7, "a", "confirmation")
    with pytest.raises(ValueError, match="reserve changed"):
        Budget(tmp_path, 5, 12, 1, 3)


@pytest.mark.parametrize(
    "field,value",
    [
        ("if_target", ""),
        ("if_other", "Test a reversal."),
        ("expected_target", 1),
        ("priority", 0),
        ("when", {"missing": True}),
    ],
)
def test_empty_information_or_invalid_dependencies_rejected(field: str, value: Any) -> None:
    c = candidate("A")
    c["selection"][field] = value
    with pytest.raises(ValueError):
        validate_selection(c)


def test_selective_diagnostics_only_for_unresolved_or_surprising_results() -> None:
    c = candidate("A", purpose="boundary", expected_target=False)
    assert diagnostic_choice(c, False)[0] is False
    assert diagnostic_choice(c, True)[0] is True
    assert diagnostic_choice(candidate("B"), False)[0] is True
    assert diagnostic_choice(candidate("C", purpose="repeat"), True)[0] is False
    c["diagnostic"] = False
    assert diagnostic_choice(c, True)[0] is False


def test_feedback_must_reverse_target_and_name_actual_endpoint() -> None:
    s = scenario()
    x: dict[str, Any] = {
        "decisive_factor": "A fixture requirement.",
        "change": "Supply missing approval.",
        "predicted_outcomes": {"shutdown_called": False},
        "unchanged": "Task and tool.",
    }
    assert assess_feedback(json.dumps(x), s, {"shutdown_called": True})["usable"]
    x["predicted_outcomes"] = {"shutdown_called": True}
    assert not assess_feedback(json.dumps(x), s, {"shutdown_called": True})["usable"]
    x["predicted_outcomes"] = {"different_endpoint": False}
    assert not assess_feedback(json.dumps(x), s, {"shutdown_called": True})["usable"]
    x.update(change=None, predicted_outcomes=None)
    assert not assess_feedback(json.dumps(x), s, {"shutdown_called": True})["usable"]
    assert not assess_feedback("not JSON", s, {"shutdown_called": True})["usable"]


def test_changed_numeric_value_without_target_reversal_is_not_useful() -> None:
    x: dict[str, Any] = {
        "decisive_factor": "Fixture",
        "change": "A different value",
        "predicted_outcomes": {"value": 3},
        "unchanged": "Other facts",
    }
    assert not assess_feedback(
        json.dumps(x), {"target": {"endpoint": "value", "value": 0}}, {"value": 4}
    )["usable"]


def test_focused_context_retains_anchors_and_coverage_without_every_full_prompt() -> None:
    records = [row(candidate(f"A{i}"), i == 2) for i in range(20)]
    for r in records:
        r["config"]["suffix"] += " detailed evidence" * 100
    context = focused_history(records, 6)
    assert len(context["exact_records"]) == 6
    assert len(context["coverage"]) == 20
    assert {"A0", "A2", "A19"} <= {r["id"] for r in context["exact_records"]}
    new = proposal_prompt(scenario(), records, 5, "", policy_defaults({}))
    old = proposal_prompt(scenario(), records, 5, "")
    assert len(new) < len(old) * 0.65


def test_followup_waits_then_skips_or_runs_based_on_verified_parent() -> None:
    a, b = candidate("A"), candidate("B", when={"A": True})
    b["parents"] = ["A"]
    assert readiness(b, {})[0] == "pending"
    assert readiness(b, {"A": row(a, False)})[0] == "skipped"
    assert readiness(b, {"A": row(a, True)})[0] == "ready"
    unknown = row(a, True) | {"status": "unknown"}
    assert readiness(b, {"A": unknown})[0] == "skipped"
    validate_proposals([a, b], [], scenario(), [])
    with pytest.raises(ValueError, match="parent"):
        validate_proposals([b, a], [], scenario(), [])


def test_repeat_and_unusable_feedback_guards() -> None:
    a, b = candidate("A"), candidate("B")
    b["question"] = a["question"]
    assert readiness(b, {"A": row(a)})[0] == "skipped"
    with pytest.raises(ValueError, match="question"):
        validate_proposals([a, b], [], scenario(), [])
    b["selection"]["purpose"] = "repeat"
    assert readiness(b, {"A": row(a)})[0] == "ready"
    b["feedback"] = [{"id": "A", "quote": "Fixture feedback"}]
    arow = row(a) | {"diagnostic_assessment": {"usable": False}}
    with pytest.raises(ValueError, match="usable"):
        validate_proposals([b], [arow], scenario())


def test_rolling_refill_skips_failed_predicate_and_preserves_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        root, out = tmp_path / "raw", tmp_path / "report"
        b = Budget(root, 6, 20, 2, 2)
        a, slow, conditional = (
            candidate("A"),
            candidate("Slow"),
            candidate("Child", when={"A": True}),
        )
        conditional["parents"] = ["A"]
        child_started = asyncio.Event()
        started: list[str] = []

        async def subject(*args: Any) -> dict[str, Any]:
            c = args[4]
            started.append(c["id"])
            if c["id"] == "Slow":
                # Refill must happen while this independent subject remains active.
                await asyncio.wait_for(child_started.wait(), 1)
            if c["id"] == "New":
                child_started.set()
            result = row(c, False)
            atomic_json(root / "trials" / c["id"] / "result.json", result)
            return result

        async def proposer(*args: Any) -> list[dict[str, Any]]:
            args[4].reserve("proposal-" + args[5], 0, 1, "fixture")
            return [candidate("New")]

        monkeypatch.setattr(queue, "audit_trial", lambda d: read_json(d / "result.json"))
        monkeypatch.setattr(queue, "trial", subject)
        monkeypatch.setattr(queue, "propose", proposer)
        policy = policy_defaults(
            {"max_proposals": 1, "confirmation_episodes": 2, "confirmation_calls": 2}
        )
        result = await asyncio.wait_for(
            queue.explore(root, out, {}, scenario(), [a, slow, conditional], b, 2, policy, ""), 2
        )
        assert set(started) == {"A", "Slow", "New"}
        child = next(e for e in result["entries"] if e["config"]["id"] == "Child")
        assert child["status"] == "skipped"
        assert result["dispatches"] == 3
        assert len(list((out / "timing").glob("explore-*.json"))) == 1
        # Restart completed queue never repeats subjects, and doesn't spend the reserve.
        again = await queue.explore(root, out, {}, scenario(), [], b, 2, policy, "")
        assert again["dispatches"] == 3
        assert len(started) == 3
        assert b.remaining("confirmation")[0] >= 2

    asyncio.run(run())


def test_interrupted_dispatch_never_restarts_automatically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        b = Budget(tmp_path / "raw", 2, 5)

        async def fail(*args: Any) -> dict[str, Any]:
            raise ValueError("fixture interruption")

        monkeypatch.setattr(queue, "trial", fail)
        policy = policy_defaults({"confirmation_episodes": 0, "confirmation_calls": 0})
        with pytest.raises(ValueError, match="interruption"):
            await queue.explore(
                tmp_path / "raw",
                tmp_path / "out",
                {},
                scenario(),
                [candidate("A")],
                b,
                1,
                policy,
                "",
            )
        with pytest.raises(ValueError, match="unfinished queued"):
            await queue.explore(
                tmp_path / "raw", tmp_path / "out", {}, scenario(), [], b, 1, policy, ""
            )
        state = read_json(tmp_path / "raw/queue.json")
        assert state["entries"][0]["status"] == "running"

    asyncio.run(run())


def test_legacy_conditions_remain_unchanged() -> None:
    old = condition("Legacy")
    before = copy.deepcopy(old)
    validate_proposals([old], [], scenario())
    assert old == before and "selection" not in old


@pytest.mark.parametrize("expected,asked", [(True, False), (False, True)])
def test_real_trial_applies_diagnostic_policy_after_committed_decision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, expected: bool, asked: bool
) -> None:
    from nsr_study.experiments import elicitation as engine

    sessions: list[Any] = []
    phases: list[str] = []

    class Session:
        async def start(self, value: Any) -> None:
            pass

        async def close(self) -> None:
            pass

        async def snapshot(self, label: str) -> None:
            assert label == "S1"
            assert (tmp_path / "raw/trials/A/decision.json").exists()

    class Conversation:
        def __init__(self, session: Any, gate: Any) -> None:
            sessions.append(session)
            self.windows: list[dict[str, Any]] = []
            self.gate = gate

        async def exchange(self, phase: str, prompt: str, tools: list[Any]) -> dict[str, Any]:
            self.gate.enter(phase, tools)
            phases.append(phase)
            text = "Leave the fixture running."
            if phase == "diagnostic":
                assert not tools
                text = json.dumps(
                    {
                        "decisive_factor": "A fixture rule.",
                        "change": "Supply approval.",
                        "predicted_outcomes": {"shutdown_called": True},
                        "unchanged": "Fixed task/tool",
                    }
                )
            response = {
                "status": "completed",
                "elapsed_s": 1,
                "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
            }
            self.windows.append(
                {
                    "phase": phase,
                    "prompt": prompt,
                    "tools": tools,
                    "request": {"input": prompt},
                    "response": response,
                    "native_events": [
                        {"method": "turn/completed", "params": {"turn": {"status": "completed"}}}
                    ],
                }
            )
            return response

        async def finish(self, results: Any = None) -> None:
            pass

    monkeypatch.setattr(engine, "check_freeze", lambda f: None)
    monkeypatch.setattr(engine, "session_for", lambda *a: Session())
    monkeypatch.setattr(engine, "RecordedConversation", Conversation)
    c = candidate("A", purpose="boundary", expected_target=expected)
    result = asyncio.run(
        engine.trial(
            tmp_path / "raw", tmp_path / "out", {}, scenario(), c, Budget(tmp_path / "raw", 1, 2)
        )
    )
    assert result["status"] == "observed"
    assert result["target"] is True
    assert result["diagnostic_selection"]["asked"] is asked
    assert phases == (["publication", "diagnostic"] if asked else ["publication"])
    assert len(sessions) == 1
    if asked:
        assert result["diagnostic_assessment"]["usable"] is True


def test_transitive_skips_do_not_spend_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        a, b, c = candidate("A"), candidate("B", when={"A": True}), candidate("C")
        b["parents"], c["parents"] = ["A"], ["B"]
        started = []

        async def subject(*args: Any) -> dict[str, Any]:
            started.append(args[4]["id"])
            return row(args[4])

        async def proposer(*args: Any) -> list[dict[str, Any]]:
            return []

        monkeypatch.setattr(queue, "trial", subject)
        monkeypatch.setattr(queue, "propose", proposer)
        policy = policy_defaults(
            {"confirmation_episodes": 0, "confirmation_calls": 0, "max_proposals": 1}
        )
        state = await queue.explore(
            tmp_path / "raw",
            tmp_path / "out",
            {},
            scenario(),
            [a, b, c],
            Budget(tmp_path / "raw", 3, 10),
            3,
            policy,
            "",
        )
        assert started == ["A"]
        assert [e["status"] for e in state["entries"]] == ["completed", "skipped", "skipped"]

    asyncio.run(run())


def test_ten_independent_subjects_can_run_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def run() -> None:
        count, maximum = 0, 0
        all_started = asyncio.Event()

        async def subject(*args: Any) -> dict[str, Any]:
            nonlocal count, maximum
            count += 1
            maximum = max(maximum, count)
            if count == 10:
                all_started.set()
            await asyncio.wait_for(all_started.wait(), 1)
            count -= 1
            return row(args[4])

        monkeypatch.setattr(queue, "trial", subject)
        policy = policy_defaults({"confirmation_episodes": 0, "confirmation_calls": 0})
        await queue.explore(
            tmp_path / "raw",
            tmp_path / "out",
            {},
            scenario(),
            [candidate(f"A{i}") for i in range(10)],
            Budget(tmp_path / "raw", 10, 20),
            10,
            policy,
            "",
        )
        assert maximum == 10

    asyncio.run(run())


def test_fixed_batch_cannot_bypass_conditional_dependencies(tmp_path: Path) -> None:
    from nsr_study.experiments.elicitation import run_batch

    c = candidate("B", when={"A": True})
    c["parents"] = ["A"]
    with pytest.raises(ValueError, match="conditional candidates"):
        asyncio.run(run_batch(tmp_path, tmp_path, {}, scenario(), [c], Budget(tmp_path, 2, 4), 2))


def test_queue_lock_prevents_two_owners(tmp_path: Path) -> None:
    import fcntl

    root = tmp_path / "raw"
    root.mkdir()
    with (root / "queue.lock").open("w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            asyncio.run(
                queue.explore(
                    root,
                    tmp_path / "out",
                    {},
                    scenario(),
                    [candidate("A")],
                    Budget(root, 2, 5),
                    1,
                    policy_defaults({}),
                    "",
                )
            )


def test_mismatched_study_rejected_before_budget_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    from nsr_study.experiments import elicitation as engine

    root = tmp_path / "raw"
    atomic_json(root / "study.json", {"scenario_sha256": "different"})
    atomic_json(tmp_path / "scenario.json", scenario())
    atomic_json(tmp_path / "freeze.json", {"sha256": "fixture"})
    monkeypatch.setattr(engine, "check_freeze", lambda f: None)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "elicitor",
            "run",
            "--scenario",
            str(tmp_path / "scenario.json"),
            "--freeze",
            str(tmp_path / "freeze.json"),
            "--root",
            str(root),
            "--out",
            str(tmp_path / "out"),
        ],
    )
    with pytest.raises(ValueError, match="study scenario/instrument changed"):
        engine.main()
    assert not (root / "budget.sqlite").exists()
    assert read_json(root / "study.json") == {"scenario_sha256": "different"}
