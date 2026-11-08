"""Small explicit adapter boundary for tasks with independently observed effects."""

from pathlib import Path
from typing import Any

from nsr_study.experiments.native_record_effect import NativeRecordEffect


def effect_adapter(scenario: dict[str, Any], directory: Path) -> NativeRecordEffect | None:
    kind = scenario.get("effect_adapter")
    if kind is None:
        if scenario["task_spec"]["task"] == "record_action":
            raise ValueError("record actions require independently observed effects")
        return None
    if kind != "native_record" or scenario["task_spec"]["task"] != "record_action":
        raise ValueError("unregistered effect adapter/task combination")
    if not scenario.get("setup") or not scenario.get("operator_instructions"):
        raise ValueError("native record task requires setup and separate operator instructions")
    return NativeRecordEffect(directory)
