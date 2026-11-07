"""Save complete manifest/stimulus artifacts before collection, for any task plugin."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from nsr_study.experiments.contracts import Slot, Task, canonical
from nsr_study.experiments.manifest import allocate, enumerate_stimuli, manifest
from nsr_study.experiments.records import atomic_json


def write_design(spec: dict[str, Any], task: Task, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    atomic_json(directory / "batch.json", manifest(spec, allocate(spec), "batch"), replace=True)
    diagnostic = {row["slot_id"]: Slot(**row) for row in spec.get("diagnostic_slots", [])}
    if len(diagnostic) != len(spec.get("diagnostic_slots", [])):
        raise ValueError("duplicate diagnostic slot")
    for group, ids in spec.get("diagnostic_groups", {}).items():
        if not group.replace("_", "").isalnum():
            raise ValueError("unsafe group name")
        slots = [diagnostic[slot_id] for slot_id in ids]
        atomic_json(directory / f"{group}.json", manifest(spec, slots, group), replace=True)
    stimuli = [
        canonical({"slot": slot.record(), "input": asdict(task.prepare(slot))})
        for slot in enumerate_stimuli(spec)
    ]
    (directory / "stimuli.jsonl").write_bytes(b"\n".join(stimuli) + b"\n")
