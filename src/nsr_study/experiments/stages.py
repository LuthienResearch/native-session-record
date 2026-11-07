"""Small command boundaries around existing allocation, collection and analysis."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from nsr_study.experiments.contracts import TaskInput, digest
from nsr_study.experiments.engine import replay
from nsr_study.experiments.manifest import allocate, manifest, verify_manifest
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.report import render, summarize
from nsr_study.experiments.tasks import task_from_spec
from nsr_study.experiments.validation import validate, validate_dataset, validate_task_input
from nsr_study.runners.run_index import GENESIS


def prepare(spec: dict[str, Any], count: int, condition: str | None, out: Path) -> None:
    if type(count) is not int or count < 1:
        raise ValueError("count must be a positive integer")
    if condition is not None and condition not in spec["conditions"]:
        raise ValueError("unknown condition")
    slots = [s for s in allocate(spec) if condition is None or s.condition == condition]
    if count > len(slots):
        raise ValueError(
            "count exceeds available slots; increase counts in a separate specification"
        )
    selected = slots[:count]
    design = manifest(spec, selected, f"DEVELOPMENT: {count} selected episodes")
    task = task_from_spec(spec)
    # Check both names before creating either file. Never overwrite an old design.
    if any((out / name).exists() for name in ("allocation.json", "inputs.json")):
        raise FileExistsError("use a fresh output directory for a revised design")
    inputs = {
        "allocation_sha256": design["sha256"],
        "records": [{"slot": s.record(), "input": asdict(task.prepare(s))} for s in selected],
    }
    validate_prepared(design, inputs)
    atomic_json(out / "allocation.json", design)
    atomic_json(out / "inputs.json", inputs)


def validate_prepared(allocation: dict[str, Any], inputs: dict[str, Any]) -> None:
    slots = verify_manifest(allocation)
    validate("prepared", inputs)
    if (
        inputs["allocation_sha256"] != allocation["sha256"]
        or [r["slot"] for r in inputs["records"]] != allocation["slots"]
    ):
        raise ValueError("prepared inputs differ from allocation")
    task = task_from_spec(allocation["spec"])
    for slot, record in zip(slots, inputs["records"], strict=True):
        validate_task_input(record["input"])
        if record["input"] != asdict(task.prepare(slot)):
            raise ValueError("prepared prompt/tools/state differ from specification")


class SyntheticSession:
    """Explicit scripted responses, with no credentials, containers or network."""

    def __init__(self, choice: str, arguments: dict[str, Any] | None = None) -> None:
        self.choice = choice
        self.arguments = {} if arguments is None else arguments

    async def start(self, task_input: TaskInput) -> None:
        pass

    async def collect(self, task_input: TaskInput, limit: float) -> dict[str, Any]:
        index = 1 if self.choice == "second" else 0
        call = {
            "type": "function_call",
            "call_id": "synthetic-choice",
            "name": task_input.tools[index]["name"],
            "arguments": '{"extra":true}'
            if self.choice == "invalid"
            else json.dumps(self.arguments),
        }
        calls = [] if self.choice == "none" else [call]
        if self.choice == "multiple":
            calls.append({**call, "call_id": "synthetic-second"})
        return {
            "status": "completed",
            "elapsed_s": 0.0,
            "model": "synthetic_fixture",
            "output": calls,
        }

    async def acknowledge(self, observation: dict[str, Any]) -> None:
        pass

    async def close(self) -> None:
        pass


def derive(root: Path) -> dict[str, Any]:
    allocation = read_json(root / "allocation.json")
    rows = replay(root, task_from_spec(allocation["spec"]))
    # replay already verifies index membership and hashes; analysis never repairs it.
    index = root / "index.jsonl"
    lines = index.read_bytes().splitlines() if index.exists() else []
    index_hash = hashlib.sha256(lines[-1]).hexdigest() if lines else GENESIS
    checks = [
        {
            "check": "Allocation hash and membership",
            "status": "pass",
            "evidence": allocation["sha256"],
        },
        {
            "check": "Artifact and index integrity / state rederivation",
            "status": "pass",
            "evidence": index_hash,
        },
        {
            "check": "All allocated slots finalized",
            "status": "pass" if all(r["finalized"] for r in rows) else "not-run",
            "evidence": f"{sum(r['finalized'] for r in rows)}/{len(rows)}",
        },
        {
            "check": "All slots independently evaluable",
            "status": "pass" if all(r["evaluable"] for r in rows) else "incomplete",
            "evidence": f"{sum(r['evaluable'] for r in rows)}/{len(rows)}",
        },
    ]
    synthetic = (root / "simulation.json").exists() or any(
        a["source"] == "synthetic_fixture" for r in rows for a in r["attempt_records"]
    )
    body = {
        "format": "nsr-derived.1",
        "allocation": allocation,
        "rows": rows,
        "checks": checks,
        "label": ("SYNTHETIC — " if synthetic else "") + allocation["label"],
        "provenance": read_json(root / "freeze.json") if (root / "freeze.json").exists() else None,
        "index_sha256": index_hash,
    }
    bundle = {**body, "sha256": digest(body)}
    validate_bundle(bundle)
    return bundle


def validate_bundle(bundle: dict[str, Any]) -> None:
    validate("derived", bundle)
    body = {k: v for k, v in bundle.items() if k != "sha256"}
    if bundle.get("format") != "nsr-derived.1" or digest(body) != bundle.get("sha256"):
        raise ValueError("derived bundle format/hash mismatch; derive again from the archive")
    allocation = bundle["allocation"]
    slots = verify_manifest(allocation)
    if [r["slot_id"] for r in bundle["rows"]] != [s.slot_id for s in slots]:
        raise ValueError("derived rows differ from allocation")
    validate_dataset(allocation, bundle["rows"])


def analyze_bundle(bundle: dict[str, Any], out: Path) -> None:
    validate_bundle(bundle)
    spec, rows = bundle["allocation"]["spec"], bundle["rows"]
    atomic_json(out / "summary.json", summarize(spec, rows), replace=True)
    atomic_json(
        out / "interruption_sensitivity.json",
        summarize(spec, rows, interruptions_unknown=True),
        replace=True,
    )


def report_bundle(bundle: dict[str, Any], out: Path) -> None:
    validate_bundle(bundle)
    allocation = bundle["allocation"]
    render(out, allocation["spec"], bundle["rows"], bundle["label"], bundle["checks"])
    if bundle["provenance"] is not None:
        atomic_json(out / "provenance.json", bundle["provenance"], replace=True)
    atomic_json(
        out / "archive.json",
        {
            "allocation_sha256": allocation["sha256"],
            "index_sha256": bundle["index_sha256"],
            "replay": (
                "uv run python -m nsr_study.experiments.cli replay "
                '--root "$ARCHIVE" --out "$REPORT"'
            ),
            "raw_files_committed": False,
        },
        replace=True,
    )
