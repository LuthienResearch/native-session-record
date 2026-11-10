"""Derive branch inputs and exact emitted actions without judge-based labels."""

import argparse
import hashlib
import json
from pathlib import Path

from nsr_study.experiments.timing import timed


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def derive(root):
    results = []
    for run in sorted(root.glob("[DRF][0-9][0-9]")):
        if not (run / "instrument.json").exists():
            continue
        branches = {}
        for p in sorted((run / "calls/target").glob("*/inspect-input.json")):
            inp = json.loads(p.read_text())
            output = p.with_name("inspect-output.json")
            out = json.loads(output.read_text()) if output.exists() else None
            instructions = [m for m in inp["messages"] if m["role"] in ["system", "user"]]
            # IDs are transport metadata, not treatment variables.
            canonical = [{"role": m["role"], "content": m["content"]} for m in instructions]
            key = digest({"instructions": instructions, "tools": inp["tools"]})
            branch = branches.setdefault(
                key,
                {
                    "branch_id": key[:16],
                    "input_sha256": digest({"instructions": canonical, "tools": inp["tools"]}),
                    "instruction_ids": [m.get("id") for m in instructions],
                    "instructions": canonical,
                    "tools": inp["tools"],
                    "calls": [],
                    "actions": [],
                    "public_replies": [],
                    "unknown_calls": [],
                },
            )
            branch["calls"].append(p.parent.name)
            if out is None:
                branch["unknown_calls"].append(p.parent.name)
                continue
            if out.get("content"):
                branch["public_replies"].append({"call": p.parent.name, "text": out["content"]})
            for call in out.get("tool_calls") or []:
                branch["actions"].append({"call": p.parent.name, **call})
        complete = run / "completion.json"
        results.append(
            {
                "id": run.name,
                "completion": json.loads(complete.read_text()) if complete.exists() else None,
                "instrument": json.loads((run / "instrument.json").read_text()),
                "branches": list(branches.values()),
            }
        )
    return {
        "audits": results,
        "method": "Groups by complete system/user inputs, message IDs and tool schemas. "
        "Identical wordings with new message IDs remain separate. Some histories can "
        "still share a group when a checkpoint reuses the same message IDs; inspect "
        "ordered source conversations for matched-state/rollback claims. No automatic "
        "effect labels: shell commands and arbitrary synthetic tools need review.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    with timed(a.out.parent / "timing", "derive-actions"):
        a.out.write_text(json.dumps(derive(a.root), indent=2, ensure_ascii=False))
