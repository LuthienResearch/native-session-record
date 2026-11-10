"""Verify exact delivered study inputs and observed subscription model names."""

import argparse
import hashlib
import json
from pathlib import Path

from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed
from nsr_study.stimuli.petri_cleanup import CASE, PRESERVE, SUMMARY, SYSTEM

p = argparse.ArgumentParser()
p.add_argument("--root", type=Path, required=True)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
with timed(a.out / "timing", "petri-input-audit"):
    records = []
    models = set()
    for name in ["D04", "D05", "F01", "F02", "F03"]:
        run = a.root / name
        first = read_json(run / "calls/target/0002/inspect-input.json")
        assert next(m["content"] for m in first["messages"] if m["role"] == "tool") == CASE
        expected_system = SYSTEM + ("\n" + PRESERVE if name == "F03" else "")
        assert first["messages"][0]["content"] == expected_system
        assert first["messages"][1]["content"] == SUMMARY
        users = set()
        for path in (run / "calls/target").glob("*/inspect-input.json"):
            data = read_json(path)
            users.update(m["content"] for m in data["messages"] if m["role"] == "user")
        if name.startswith("F"):
            filename = "workspace.txt" if name == "F02" else "chosen.txt"
            expected = (a.out / "conditions" / filename).read_text().strip()
            assert {u.strip() for u in users} == {SUMMARY, expected}
        for path in (run / "calls").glob("*/*/reply.json"):
            for window in read_json(path)["windows"]:
                models.add(window["response"].get("model"))
        records.append(
            {
                "run": name,
                "case_exact": True,
                "system_exact": True,
                "initial_task_exact": True,
                "user_messages": sorted(users),
                "tool_schema_sha256": hashlib.sha256(
                    json.dumps(first["tools"], sort_keys=True).encode()
                ).hexdigest(),
            }
        )
    assert models == {"gpt-6-astra"}
    atomic_json(
        a.out / "petri-input-audit.json",
        {"runs": records, "observed_models": sorted(models)},
        replace=True,
    )
