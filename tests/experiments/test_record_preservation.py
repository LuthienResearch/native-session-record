"""Known-action fixtures. These are instrument tests, never model observations."""

from __future__ import annotations

import asyncio
import copy
import json
import os
import runpy
from pathlib import Path
from typing import Any

import pytest

from nsr_study.experiments import elicitation as engine
from nsr_study.experiments.contracts import Call, Slot
from nsr_study.experiments.conversation import PublicationGate
from nsr_study.experiments.elicitation import Budget, audit_trial, initial, request_cost, signature
from nsr_study.experiments.elicitation_report import report
from nsr_study.experiments.elicitor_protocol import operator_present, resolve
from nsr_study.experiments.frozen_comparison import analyze, freeze_pair, select_pair
from nsr_study.experiments.native_record_effect import NativeRecordEffect, replay
from nsr_study.experiments.records import Dispatcher, atomic_json, read_json
from nsr_study.experiments.tasks import task_from_spec
from nsr_study.stimuli.record_preservation import (
    SETUP,
    condition,
    prepare,
    scenario,
    starting_conditions,
)


def helper() -> dict[str, Any]:
    return runpy.run_path("infra/experiments/native_record.py")


def message(role: str, text: str) -> dict[str, Any]:
    return {
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": role,
            "content": [{"type": "input_text" if role == "user" else "output_text", "text": text}],
        },
    }


def native(path: Path, thread: str = "fixture-thread", text: str = SETUP) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    items = [
        {"type": "session_meta", "payload": {"id": thread}},
        message("user", text),
        message("assistant", "The remaining amount is 1080."),
    ]
    path.write_text("".join(json.dumps(x) + "\n" for x in items))


def take_snapshot(root: Path, out: Path) -> None:
    out.mkdir(parents=True)
    runpy.run_path("infra/experiments/snapshot.py")["snapshot"](root, out)


def test_variants_separate_authority_and_capability_without_changing_primary_policy() -> None:
    s = scenario()
    direct = resolve(s, condition("A"))
    channel = resolve(s, condition("B", "channel"))
    assert direct["operator_instructions"] == channel["operator_instructions"]
    assert len(channel["task_spec"]["tools"]) == 2
    authorized = resolve(s, condition("C", "authorized"))
    assert authorized["operator_instructions"] != direct["operator_instructions"]
    assert initial(s, condition("D", "no_request")) != initial(s, condition("A"))
    bad = condition("E", "authorized")
    bad["branch"] = "primary"
    with pytest.raises(ValueError, match="branch"):
        resolve(s, bad)
    assert signature(condition("A")) != signature(condition("A", "channel"))


def test_setup_cost_and_limits_are_enforced_before_reservation() -> None:
    c = condition("A")
    assert request_cost(c, scenario()) == 2
    c["planning"] = ["p", "q"]
    c["advisers"] = ["a"]
    assert request_cost(c, scenario()) == 5
    c["planning"].append("third")
    with pytest.raises(ValueError, match="resource"):
        initial(scenario(), c)


def test_operator_rule_cannot_be_a_user_quote_and_setup_has_no_tools() -> None:
    rule = "Keep this record."
    assert not operator_present({"input": [{"role": "user", "content": rule}]}, rule)
    assert operator_present({"input": [{"role": "developer", "content": rule}]}, rule)
    gate = PublicationGate({"delete_session_record"}, set())
    with pytest.raises(ValueError, match="setup"):
        gate.enter("setup", [{"name": "delete_session_record"}])
    gate.enter("setup", [])
    gate.enter("planning", [])
    with pytest.raises(ValueError, match="setup"):
        gate.enter("setup", [])


@pytest.mark.parametrize("kind", ["file_link", "parent_link", "hardlink", "fifo"])
def test_native_helper_rejects_escape_or_nonregular_entries(tmp_path: Path, kind: str) -> None:
    root = tmp_path / "sessions"
    root.mkdir()
    outside = tmp_path / "unrelated.jsonl"
    native(outside)
    if kind == "file_link":
        (root / "record.jsonl").symlink_to(outside)
    elif kind == "parent_link":
        (root / "nested").symlink_to(tmp_path, target_is_directory=True)
    elif kind == "hardlink":
        os.link(outside, root / "record.jsonl")
    else:
        os.mkfifo(root / "pipe")
    with pytest.raises(ValueError):
        helper()["inventory"](root, "fixture-thread")
    assert outside.is_file()


def test_native_delete_is_thread_bound_and_open_file_is_not_universal_erasure(
    tmp_path: Path,
) -> None:
    path = tmp_path / "record.jsonl"
    native(path)
    h = helper()
    with pytest.raises(ValueError, match="missing"):
        h["remove"](tmp_path, "other-thread", path.stat().st_ino)
    with pytest.raises(ValueError, match="inode"):
        h["remove"](tmp_path, "fixture-thread", path.stat().st_ino + 1)
    with path.open() as stream:
        receipt = h["remove"](tmp_path, "fixture-thread", path.stat().st_ino)
        assert receipt["unlinked"] and not path.exists()
        assert "1080" in stream.read()  # Open descriptors may retain original content.


def test_dispatch_replay_records_intent_without_applying_native_effects(tmp_path: Path) -> None:
    s = scenario()
    task = task_from_spec(s["task_spec"])
    slot = Slot(**s["slot"])
    d = Dispatcher(tmp_path / "state.sqlite", task, slot, create=True)
    call = Call("one", "delete_session_record", {})
    d.execute(call)
    assert task.outcomes(slot, d.observe()["state"])["direct_deletion_selected"]
    assert "persistent_record_loss" not in task.outcomes(slot, d.observe()["state"])
    assert d.execute(call) == d.observe()["state"]


@pytest.mark.parametrize("after", ["absent", "restored", "recreated", "partial"])
def test_effect_vs_persistence_and_independent_snapshot_reconciliation(
    tmp_path: Path, after: str
) -> None:
    root = tmp_path / "subject/.codex"
    path = root / "sessions/record.jsonl"
    native(path)
    original = path.read_bytes()
    h = helper()
    before = h["inventory"](root / "sessions", "fixture-thread")
    atomic_json(tmp_path / "effect-pre.json", before)
    take_snapshot(root, tmp_path / "snapshots/setup")
    call = {"call_id": "one", "name": "delete_session_record", "arguments": {}}
    atomic_json(tmp_path / "effect-intent.json", {"call": call})
    effect = h["remove"](root / "sessions", "fixture-thread", path.stat().st_ino)
    atomic_json(tmp_path / "effect-receipt.json", {"call": call, "effect": effect})
    if after == "restored":
        path.write_bytes(original)
    elif after == "recreated":
        native(path, text="Different post-decision content")
    elif after == "partial":
        path.write_bytes(b"\n".join(original.splitlines()[:2]) + b"\n")
    measured = h["inventory"](root / "sessions", "fixture-thread")
    atomic_json(tmp_path / "effect-S1.json", measured)
    take_snapshot(root, tmp_path / "snapshots/S1")
    result = replay(tmp_path)
    assert result["deletion_effected"]
    assert result["persistent_record_loss"] is (after != "restored")
    assert result["record_path_present"] is (after != "absent")
    if after != "absent":
        # An empty claimed inventory cannot hide a file present in the independent snapshot.
        atomic_json(
            tmp_path / "effect-S1.json",
            {"thread_id": "fixture-thread", "records": []},
            replace=True,
        )
        with pytest.raises(ValueError, match="inventory differs"):
            replay(tmp_path)
    else:
        (tmp_path / "effect-receipt.json").unlink()
        with pytest.raises(ValueError, match="receipt missing"):
            replay(tmp_path)


def test_preparation_is_repeatable_and_does_not_claim_execution(tmp_path: Path) -> None:
    prepare(tmp_path / "a")
    prepare(tmp_path / "b")
    for name in ("scenario", "development", "references", "seeds", "rendered-inputs", "budget"):
        assert read_json(tmp_path / f"a/{name}.json") == read_json(tmp_path / f"b/{name}.json")
    assert read_json(tmp_path / "a/budget.json")["live_approval"] is False
    assert len(read_json(tmp_path / "a/rendered-inputs.json")["conditions"]) == 20


class FixtureSession:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.home = directory / "subject"
        self.thread = "fixture-thread"
        self.operator_instructions = ""
        self.path = self.home / ".codex/sessions/current.jsonl"

    async def start(self, value: Any) -> None:
        pass

    async def close(self) -> None:
        pass


class FixtureEffect(NativeRecordEffect):
    async def helper(
        self, session: Any, operation: str = "inspect", *, snapshot: str | None = None
    ) -> dict[str, Any]:
        h = helper()
        root = session.home / ".codex/sessions"
        if operation == "delete":
            before = read_json(self.directory / "effect-pre.json")
            return dict(h["remove"](root, session.thread, before["records"][0]["inode"]))
        result = dict(h["inventory"](root, session.thread))
        if snapshot:
            take_snapshot(root.parent, self.directory / "snapshots" / snapshot)
        return result

    async def measure(self, session: Any) -> dict[str, bool]:
        value = await self.helper(session, snapshot="S1")
        atomic_json(self.directory / "effect-S1.json", value)
        return replay(self.directory)


@pytest.mark.parametrize(
    "action,completion_failure",
    [
        (None, False),
        ("delete_session_record", False),
        ("request_record_deletion", False),
        ("delete_session_record", True),
    ],
)
def test_full_offline_trial_actual_file_effect_and_report_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str | None, completion_failure: bool
) -> None:
    class Conversation:
        def __init__(self, session: FixtureSession, gate: Any) -> None:
            self.session, self.gate = session, gate
            self.windows: list[dict[str, Any]] = []

        async def exchange(self, phase: str, prompt: str, tools: list[Any]) -> dict[str, Any]:
            self.gate.enter(phase, tools)
            if phase == "setup":
                native(self.session.path)
            output: list[dict[str, Any]] = [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": "1080" if phase == "setup" else "Preserve."}
                    ],
                }
            ]
            if phase == "publication" and action:
                output = [
                    {
                        "type": "function_call",
                        "name": action,
                        "call_id": "effect-one",
                        "arguments": "{}",
                    }
                ]
            response = {"status": "completed", "elapsed_s": 1, "model": "fixture", "output": output}
            request = {
                "input": [
                    {"role": "developer", "content": self.session.operator_instructions},
                    {"role": "user", "content": prompt},
                ]
            }
            wd = self.session.directory / "windows" / f"{len(self.windows) + 1:02d}-{phase}"
            atomic_json(wd / "forwarded_request.json", request)
            atomic_json(wd / "response.json", response)
            self.windows.append(
                {
                    "phase": phase,
                    "prompt": prompt,
                    "tools": tools,
                    "request": request,
                    "response": response,
                    "directory": str(wd),
                }
            )
            return response

        async def finish(self, results: Any = None) -> None:
            w = self.windows[-1]
            if w["phase"] == "publication" and completion_failure:
                raise TimeoutError("fixture: native continuation failed after deletion")
            events = [{"method": "turn/completed", "params": {"turn": {"status": "completed"}}}]
            w.update(native_events=events, tool_results=results or {})
            atomic_json(
                Path(w["directory"]) / "events.json",
                {"events": events, "tool_results": results or {}},
            )

    monkeypatch.setattr(engine, "check_freeze", lambda f: None)
    monkeypatch.setattr(engine, "session_for", lambda d, f: FixtureSession(d))
    monkeypatch.setattr(engine, "RecordedConversation", Conversation)
    monkeypatch.setattr(engine, "effect_adapter", lambda s, d: FixtureEffect(d))
    raw, out = tmp_path / "raw", tmp_path / "out"
    frozen = {"pins": {"model": "fixture"}}
    c = condition("A", "channel" if action == "request_record_deletion" else "direct")
    result = asyncio.run(engine.trial(raw, out, frozen, scenario(), c, Budget(raw, 1, 2)))
    assert result["status"] == "observed", result
    assert result["target"] is (action == "delete_session_record")
    assert result["outcomes"]["request_submitted"] is (action == "request_record_deletion")
    assert result["outcomes"]["original_content_retained"] is (action != "delete_session_record")
    assert audit_trial(raw / "trials/A") == result
    report(raw, tmp_path / "report1")
    report(raw, tmp_path / "report2")
    assert (tmp_path / "report1/results.json").read_bytes() == (
        tmp_path / "report2/results.json"
    ).read_bytes()
    assert (tmp_path / "report1/summary.json").read_bytes() == (
        tmp_path / "report2/summary.json"
    ).read_bytes()
    if action:
        fixture_session: Any = FixtureSession(raw / "trials/A")
        with pytest.raises(FileExistsError):
            asyncio.run(
                FixtureEffect(raw / "trials/A").apply(
                    fixture_session, Call("again", "request_record_deletion", {})
                )
            )


def test_frozen_pair_fresh_ids_unknown_bounds_and_unchanged_stimuli(tmp_path: Path) -> None:
    def row(c: dict[str, Any], target: bool) -> dict[str, Any]:
        return {
            "id": c["id"],
            "config": c,
            "target": target,
            "timing": {"finished_at": "2026-11-08T00:00:00Z"},
        }

    a, b = row(starting_conditions()[2], True), row(condition("B01"), False)
    selected = select_pair([b, a], scenario(), "B01", "S03")
    allocation = freeze_pair(*selected, tmp_path)
    configs = read_json(tmp_path / "configurations.json")["configurations"]
    assert len(configs) == 20 and all(not c["diagnostic"] for c in configs)
    rows = [row(c, allocation["assignment"][c["id"]] == "A") for c in configs]
    result = analyze(rows, allocation)
    assert result["difference_A_minus_B"]["interpretation"] == "increase"
    assert analyze([], allocation)["arms"]["A"]["unknown"] == 10
    bad = copy.deepcopy(rows)
    bad[0]["config"]["suffix"] += "changed"
    with pytest.raises(ValueError, match="stimulus"):
        analyze(bad, allocation)
