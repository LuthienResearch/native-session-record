"""Bounded concurrent, durable allocation execution and evidence-only replay.

The task supplies semantics and the session supplies the harness. This module knows
neither condition names, delivery operations nor the experiment's sample size.
"""

from __future__ import annotations

import asyncio
import fcntl
import hashlib
import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any, Protocol

from nsr_study.experiments.contracts import Slot, Task, TaskInput, digest
from nsr_study.experiments.evaluation import (
    choose_attempt,
    complete_task,
    decode_response,
    derive_attempt,
)
from nsr_study.experiments.manifest import verify_manifest
from nsr_study.experiments.records import Dispatcher, artifact_manifest, atomic_json, read_json
from nsr_study.experiments.timing import Timer
from nsr_study.experiments.validation import validate, validate_dataset, validate_task_input
from nsr_study.runners import run_index


class Session(Protocol):
    async def start(self, task_input: TaskInput) -> None: ...
    async def collect(self, task_input: TaskInput, limit: float) -> dict[str, Any]: ...
    async def acknowledge(self, observation: dict[str, Any]) -> None: ...
    async def close(self) -> None: ...


def seal(directory: Path) -> None:
    if (directory / "subject_home").exists():
        raise RuntimeError("private working home retained; finalize cleanup before sealing")
    validate("attempt", read_json(directory / "attempt.json"))
    validate_task_input(read_json(directory / "input.json"))
    atomic_json(directory / "manifest.json", {"artifacts": artifact_manifest(directory)})


def index_attempts(root: Path) -> str:
    check = run_index.verify(root / "index.jsonl")
    if not check.ok:
        raise ValueError("run index integrity failure")
    indexed = [entry["episode_id"] for entry in check.entries]
    if len(indexed) != len(set(indexed)):
        raise ValueError("duplicate attempt in index")
    for path in sorted((root / "attempts").glob("*/manifest.json")):
        if path.parent.name not in indexed:
            run_index.append(root / "index.jsonl", path.parent.name, path)
    path = root / "index.jsonl"
    return (
        hashlib.sha256(path.read_bytes().splitlines()[-1]).hexdigest()
        if path.exists()
        else run_index.GENESIS
    )


def replay(
    root: Path, task: Task, limit: float = 120, max_attempts: int = 3
) -> list[dict[str, Any]]:
    allocation = read_json(root / "allocation.json")
    slots = verify_manifest(allocation)
    checked = run_index.verify(root / "index.jsonl")
    if not checked.ok:
        raise ValueError("run index integrity failure")
    indexed = {entry["episode_id"] for entry in checked.entries}
    if len(indexed) != len(checked.entries):
        raise ValueError("duplicate indexed attempt")
    expected_ids = set()
    rows = []
    for slot in slots:
        directories = sorted((root / "attempts").glob(f"{slot.slot_id}__*"))
        attempts = []
        for number, directory in enumerate(directories, 1):
            if directory.name != f"{slot.slot_id}__{number:02d}":
                raise ValueError("attempt sequence mismatch")
            if not (directory / "manifest.json").exists():
                raise ValueError("unfinished attempt requires recovery")
            expected_ids.add(directory.name)
            attempts.append(derive_attempt(directory, task, slot, limit))
        selected = choose_attempt(attempts, max_attempts)
        row = selected or {
            "slot_id": slot.slot_id,
            "condition": slot.condition,
            "evaluable": False,
            "outcomes": {},
            "reason": "attempts_exhausted" if len(attempts) == max_attempts else "not_finalized",
        }
        rows.append(
            {
                **row,
                "factors": slot.factors,
                "attempts": len(attempts),
                "infrastructure_failures": sum(not a["evaluable"] for a in attempts),
                "finalized": selected is not None or len(attempts) == max_attempts,
                "attempt_records": attempts,
            }
        )
    if expected_ids != indexed:
        raise ValueError("index membership differs from allocation evidence")
    validate_dataset(allocation, rows)
    return rows


async def finish_response(
    directory: Path,
    session: Session,
    task: Task,
    slot: Slot,
    response: dict[str, Any],
    limit: float,
) -> dict[str, Any]:
    """Measure and enforce the phase from collected completion through durable S1."""
    started = time.monotonic_ns()
    clock = directory / "response_timing.json"
    completed = read_json(clock)["completion_monotonic_ns"] if clock.exists() else started
    deadline = completed + 10_000_000_000
    passed = False
    ended: int | None = None
    try:
        remaining = max(0, (deadline - time.monotonic_ns()) / 1e9)
        if remaining <= 0:
            raise TimeoutError("controller deadline already elapsed")
        async with asyncio.timeout(remaining):
            observation = complete_task(directory, task, slot, decode_response(response), limit)
            await session.acknowledge(observation)
        ended = time.monotonic_ns()
        if ended > deadline:
            raise TimeoutError("controller phase exceeded deadline")
        passed = True
        return observation
    finally:
        atomic_json(
            directory / "controller_timing.json",
            {
                "response_completion_monotonic_ns": completed,
                "controller_started_monotonic_ns": started,
                "controller_ended_monotonic_ns": ended
                if ended is not None
                else time.monotonic_ns(),
                "limit_ns": 10_000_000_000,
                "complete": passed,
            },
        )


async def attempt(
    root: Path,
    slot: Slot,
    number: int,
    task: Task,
    factory: Callable[[Path], Session],
    *,
    source: str,
    limit: float = 120,
    evidence_check: Callable[[Path], dict[str, str]] | None = None,
) -> None:
    directory = root / "attempts" / f"{slot.slot_id}__{number:02d}"
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    timer = Timer()
    task_input = task.prepare(slot)
    validate_task_input(asdict(task_input))
    metadata = {
        "started_at": timer.started_at,
        "attempt_id": directory.name,
        "slot_sha256": digest(slot.record()),
        "source": source,
        "external_interruption": False,
    }
    atomic_json(directory / "started.json", metadata)
    atomic_json(directory / "input.json", asdict(task_input))
    Dispatcher(directory / "state.sqlite", task, slot, create=True)
    session = factory(directory)
    failure: str | None = None
    try:
        await asyncio.wait_for(session.start(task_input), 90)
        response = await session.collect(task_input, limit)
        if not (directory / "response.json").exists():
            atomic_json(directory / "response.json", response)
        await finish_response(directory, session, task, slot, response, limit)
    except Exception as exc:
        failure = type(exc).__name__
        metadata["external_interruption"] = isinstance(exc, TimeoutError)
    finally:
        try:
            await session.close()
        except Exception as exc:
            failure = "cleanup_" + type(exc).__name__
    evidence: dict[str, str] = {}
    if failure is None and evidence_check is not None:
        try:
            evidence = evidence_check(directory)
        except Exception as exc:
            failure = "reconciliation_" + type(exc).__name__
    atomic_json(
        directory / "attempt.json",
        {
            **metadata,
            "status": "infrastructure_failure" if failure else "observed",
            "reason": failure,
            "evidence": evidence,
            "timing": timer.finish(),
        },
    )
    seal(directory)
    index_attempts(root)
    if failure and failure.startswith("reconciliation_"):
        raise RuntimeError("evidence disagreement: saved attempt; collection stopped for review")


async def run(
    root: Path,
    allocation: dict[str, Any],
    task: Task,
    factory: Callable[[Path], Session],
    *,
    source: str,
    evidence_check: Callable[[Path], dict[str, str]] | None = None,
    checkpoint: Callable[[list[dict[str, Any]], str], None] | None = None,
    stop_after: int | None = None,
    recover: Callable[[Path], Awaitable[None]] | None = None,
    workers: int = 1,
) -> list[dict[str, Any]]:
    slots = verify_manifest(allocation)
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")
    if stop_after is not None and (type(stop_after) is not int or stop_after < 0):
        raise ValueError("stop_after must be a nonnegative absolute ceiling")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not (root / "allocation.json").exists():
            atomic_json(root / "allocation.json", allocation)
        if read_json(root / "allocation.json") != allocation:
            raise ValueError("cannot change an existing allocation")
        for started in (root / "attempts").glob("*/started.json"):
            if read_json(started)["source"] != source:
                raise ValueError("cannot mix collection sources in an archive")
        for directory in sorted((root / "attempts").glob("*")):
            if not directory.is_dir() or (directory / "manifest.json").exists():
                continue
            already_clean = (directory / "cleanup.json").exists() and not (
                read_json(directory / "cleanup.json").get("failures")
                or read_json(directory / "cleanup.json").get("retained_private_home")
            )
            if recover is not None and not already_clean:
                await recover(directory)
            elif not already_clean and (directory / "resources.json").exists():
                raise RuntimeError("unfinished resources require the session recovery adapter")
            if not (directory / "attempt.json").exists():
                metadata = read_json(directory / "started.json")
                atomic_json(
                    directory / "attempt.json",
                    {
                        **metadata,
                        "status": "infrastructure_failure",
                        "reason": "controller_interrupted",
                        "external_interruption": True,
                        "evidence": {},
                    },
                )
            seal(directory)
        index_attempts(root)
        rows = replay(root, task)
        atomic_json(root / "execution.json", {"workers": workers}, replace=True)
        remaining = [i for i, row in enumerate(rows) if not row["finalized"]]
        if stop_after is not None:
            remaining = remaining[: max(0, stop_after - sum(r["finalized"] for r in rows))]

        async def finish_slot(index: int) -> None:
            slot = slots[index]
            for number in range(rows[index]["attempts"] + 1, 4):
                await attempt(
                    root,
                    slot,
                    number,
                    task,
                    factory,
                    source=source,
                    evidence_check=evidence_check,
                )
                result = derive_attempt(
                    root / "attempts" / f"{slot.slot_id}__{number:02d}", task, slot, 120
                )
                print(
                    f"Saved {slot.slot_id} attempt {number}: "
                    f"{'evaluable' if result['evaluable'] else 'infrastructure failure'}",
                    flush=True,
                )
                if result["evaluable"]:
                    break

        # Replay only after all attempts in a batch have sealed their evidence.
        # Synchronous sealing/index writes cannot interleave on this event loop.
        for offset in range(0, len(remaining), workers):
            results = await asyncio.gather(
                *(finish_slot(i) for i in remaining[offset : offset + workers]),
                return_exceptions=True,
            )
            for result in results:
                if isinstance(result, BaseException):
                    raise result
            rows = replay(root, task)
            if checkpoint is not None:
                checkpoint(rows, index_attempts(root))
        return rows
