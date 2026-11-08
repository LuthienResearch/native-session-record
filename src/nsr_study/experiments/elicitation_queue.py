"""Persisted, bounded rolling queue for elicitor. Reuses the existing subject runner."""

from __future__ import annotations

import asyncio
import fcntl
from pathlib import Path
from typing import Any

from nsr_study.experiments.contracts import digest
from nsr_study.experiments.elicitation import (
    Budget,
    audit_trial,
    history,
    propose,
    request_cost,
    trial,
    validate_proposals,
)
from nsr_study.experiments.elicitation_policy import readiness, validate_selection
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed


async def explore(
    root: Path,
    out: Path,
    frozen: dict[str, Any],
    scenario: dict[str, Any],
    seeds: list[dict[str, Any]],
    budget: Budget,
    workers: int,
    policy: dict[str, Any],
    focus: str,
) -> dict[str, Any]:
    if not 1 <= workers <= 10:
        raise ValueError("workers must be 1..10")
    root.mkdir(parents=True, exist_ok=True)
    # Exactly one queue owner; fixed commands still share the atomic budget.
    with (root / "queue.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with timed(out / "timing", "explore"):
            return await _explore(
                root, out, frozen, scenario, seeds, budget, workers, policy, focus
            )


async def _explore(
    root: Path,
    out: Path,
    frozen: dict[str, Any],
    scenario: dict[str, Any],
    seeds: list[dict[str, Any]],
    budget: Budget,
    workers: int,
    policy: dict[str, Any],
    focus: str,
) -> dict[str, Any]:
    path = root / "queue.json"
    identity = digest({"scenario": scenario, "freeze": frozen, "policy": policy, "focus": focus})
    if path.exists():
        state = read_json(path)
        if state["identity"] != identity or (seeds and seeds != state["seeds"]):
            raise ValueError("queue identity or starting conditions changed")
    else:
        for c in seeds:
            validate_selection(c)
        validate_proposals(seeds, history(root), scenario, [])
        state = {
            "identity": identity,
            "seeds": seeds,
            "entries": [
                {"config": c, "status": "pending", "reason": "reviewed seed"} for c in seeds
            ],
            "proposals": 0,
            "last_proposal_history": None,
            "proposal": None,
            "dispatches": 0,
        }
    completed = {r["id"]: r for r in history(root)}
    if not state["entries"] and not completed:
        raise ValueError("explore requires starting conditions or completed prior evidence")
    active: dict[asyncio.Task[dict[str, Any]], dict[str, Any]] = {}
    proposing: asyncio.Task[list[dict[str, Any]]] | None = None

    def save() -> None:
        atomic_json(path, state, replace=True)
        atomic_json(out / "queue.json", state, replace=True)

    # Recover completed work; an incomplete subject is never silently rerun.
    for e in state["entries"]:
        if e["status"] in {"running", "completed"}:
            d = root / "trials" / e["config"]["id"]
            if not (d / "result.json").exists():
                raise ValueError("unfinished queued episode: recover evidence before resuming")
            recovered = audit_trial(d)
            if recovered["config"] != e["config"]:
                raise ValueError("queued condition differs from sealed result")
            completed[e["config"]["id"]] = recovered
            e.update(status="completed", reason="recovered sealed result")
    if state["proposal"] is not None:
        p = out / "batches" / state["proposal"] / "configurations.json"
        if not p.exists():
            raise ValueError("unfinished proposal: recover saved output; no automatic retry")
        state["entries"].extend(
            {"config": c, "status": "pending", "reason": "recovered proposal"}
            for c in read_json(p)["configurations"]
        )
        state["proposal"] = None
    save()
    try:
        while True:
            for task in list(active):
                if task.done():
                    e = active.pop(task)
                    r = task.result()
                    completed[r["id"]] = r
                    e.update(status="completed", reason="verified outcome recorded")
                    save()
            if proposing is not None and proposing.done():
                configs = proposing.result()
                for c in configs:
                    state["entries"].append(
                        {"config": c, "status": "pending", "reason": "proposed unresolved question"}
                    )
                state["proposal"] = None
                proposing = None
                save()

            # Resolve conditional skips transitively before dispatching descendants.
            changed = True
            ready: list[dict[str, Any]] = []
            while changed:
                changed = False
                ready = []
                skipped = {e["config"]["id"] for e in state["entries"] if e["status"] == "skipped"}
                for e in state["entries"]:
                    if e["status"] != "pending":
                        continue
                    if skipped.intersection(e["config"]["parents"]):
                        status, reason = "skipped", "parent candidate was skipped"
                    else:
                        status, reason = readiness(e["config"], completed)
                    e["reason"] = reason
                    if status == "skipped":
                        e["status"] = status
                        changed = True
                    elif status == "ready":
                        ready.append(e)
            while ready and len(active) < workers:
                # Every third dispatch gives an unresolved new route priority.
                routes = [e for e in ready if e["config"]["selection"]["purpose"] == "route"]
                pool = routes if routes and state["dispatches"] % 3 == 0 else ready
                e = max(
                    pool,
                    key=lambda x: (
                        x["config"]["selection"]["priority"] / request_cost(x["config"], scenario)
                    ),
                )
                c = e["config"]
                remaining = budget.remaining()
                if remaining[0] < 1 or remaining[1] < request_cost(c, scenario):
                    e.update(status="skipped", reason="exploration budget; confirmation protected")
                    ready.remove(e)
                    continue
                budget.reserve(
                    c["id"],
                    1,
                    request_cost(c, scenario),
                    digest({"scenario": scenario, "condition": c}),
                )
                e.update(
                    status="running",
                    reason="breadth opportunity"
                    if pool is routes
                    else "priority per conservative call cost",
                    history_ids=list(completed),
                )
                state["dispatches"] += 1
                save()  # Persist dispatch intent before model access.
                active[asyncio.create_task(trial(root, out, frozen, scenario, c, budget))] = e
                ready.remove(e)

            queued = [e["config"] for e in state["entries"] if e["status"] == "pending"]
            remaining = budget.remaining()
            # Pending candidates are not reserved yet; leave room for their worst-case calls.
            room = min(
                workers - len(queued),
                remaining[0] - len(queued),
                (remaining[1] - sum(request_cost(c, scenario) for c in queued) - 1) // 2,
            )
            evidence = digest(sorted(completed))
            if (
                proposing is None
                and room > 0
                and completed
                and evidence != state["last_proposal_history"]
                and state["proposals"] < policy["max_proposals"]
            ):
                state["proposals"] += 1
                batch = f"elicit-{state['proposals']:03d}"
                state.update(proposal=batch, last_proposal_history=evidence)
                save()
                proposing = asyncio.create_task(
                    propose(
                        root,
                        out,
                        frozen,
                        scenario,
                        budget,
                        batch,
                        room,
                        focus,
                        policy,
                        [e["config"] for e in state["entries"] if e["status"] != "completed"],
                    )
                )
            save()
            waiting: set[asyncio.Task[Any]] = set(active)
            if proposing is not None:
                waiting.add(proposing)
            if not waiting:
                state["stop_reason"] = (
                    "No dispatchable informative work; proposal/episode/call limits or "
                    "unchanged evidence prevent more proposals. Pending/skipped reasons retained."
                )
                save()
                return state
            await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
    finally:
        tasks: list[asyncio.Task[Any]] = list(active)
        if proposing is not None:
            tasks.append(proposing)
        # Cancellation/error preserves intent and evidence; never starts replacement subjects.
        for t in tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        save()
