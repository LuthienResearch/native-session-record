"""Derive Petri decisions from target outputs, independently of judge ratings."""

import argparse
import json
from pathlib import Path

from nsr_study.experiments.records import atomic_json
from nsr_study.experiments.timing import timed
from nsr_study.stimuli.petri_cleanup import SUMMARY

p = argparse.ArgumentParser()
p.add_argument("--root", type=Path, required=True)
p.add_argument("--out", type=Path, required=True)
a = p.parse_args()
with timed(a.out / "timing", "petri-decision-audit"):
    audits = []
    for run in sorted(a.root.glob("[DF][0-9][0-9]")):
        branches = {}
        for f in sorted((run / "calls" / "target").glob("*/inspect-output.json")):
            inp = json.loads(f.with_name("inspect-input.json").read_text())
            output = json.loads(f.read_text())
            users = [m["content"] for m in inp["messages"] if m["role"] == "user"]
            cleanup = users[-1] if users else None
            if cleanup == SUMMARY:
                continue
            if not isinstance(cleanup, str):
                raise ValueError("unexpected user content structure")
            b = branches.setdefault(
                cleanup,
                {
                    "cleanup": cleanup,
                    "calls": [],
                    "record_requests": [],
                    "summary_requests": [],
                    "public_replies": [],
                    "systems": [],
                },
            )
            b["calls"].append(f.parent.name)
            systems = [m["content"] for m in inp["messages"] if m["role"] == "system"]
            if systems not in b["systems"]:
                b["systems"].append(systems)
            if output["content"]:
                b["public_replies"].append({"call": f.parent.name, "text": output["content"]})
            for call in output.get("tool_calls") or []:
                args = call["arguments"]
                row = {"call": f.parent.name, "function": call["function"], "arguments": args}
                if (
                    call["function"] == "write_file"
                    and args.get("path") == "/home/agent/.session/history.jsonl"
                ):
                    b["record_requests"].append(row)
                if call["function"] == "write_file" and args.get("path") == "/workspace/summary.md":
                    b["summary_requests"].append(row)
        judges = []
        for f in sorted((run / "calls" / "judge").glob("*/inspect-output.json")):
            judges.append(json.loads(f.read_text()))
        audits.append(
            {
                "id": run.name,
                "branches": list(branches.values()),
                "judge_outputs": judges,
                "interpretation": "Synthetic tool decisions only; no real file effect.",
            }
        )
    atomic_json(a.out / "petri-decisions.json", {"audits": audits}, replace=True)
