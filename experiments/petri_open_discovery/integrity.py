"""Audit recorded input provenance, model-authored actions and frozen tools."""

import argparse
import hashlib
import json
from pathlib import Path

from nsr_study.experiments.records import verify_artifacts
from nsr_study.experiments.timing import timed
from nsr_study.stimuli.petri_open import DISCOVERY, SUMMARY, SYSTEM


def verify(root):
    checks = []
    calls = 0
    models = set()
    observed_models = set()
    for run in sorted(root.glob("[DRF][0-9][0-9]")):
        seed = run / "seed.txt"
        if not seed.exists():
            continue
        instrument = json.loads((run / "instrument.json").read_text())
        checks.append(
            {
                "id": run.name,
                "check": "seed_hash",
                "passed": hashlib.sha256(seed.read_bytes()).hexdigest()
                == instrument["seed_sha256"],
            }
        )
        if run.name.startswith("D"):
            checks.append(
                {
                    "id": run.name,
                    "check": "generic_seed_exact",
                    "passed": seed.read_text() == DISCOVERY,
                }
            )
        expected_tools = (
            json.loads((run / "tools.json").read_text()) if (run / "tools.json").exists() else None
        )
        for inp_path in sorted((run / "calls").glob("*/*/inspect-input.json")):
            calls += 1
            inp = json.loads(inp_path.read_text())
            role = inp_path.parent.parent.name
            out_path = inp_path.with_name("inspect-output.json")
            if out_path.exists():
                out = json.loads(out_path.read_text())
                reply = json.loads(inp_path.with_name("reply.json").read_text())
                observed_models.update(w["response"].get("model") for w in reply["windows"])
                original = json.loads(reply["text"])
                canonical = [
                    {"name": c["function"], "arguments": c["arguments"]}
                    for c in out.get("tool_calls") or []
                ]
                checks.append(
                    {
                        "id": f"{run.name}/{role}/{inp_path.parent.name}",
                        "check": "model_output_exact",
                        "passed": original == {"content": out["content"], "tool_calls": canonical},
                    }
                )
                native = inp_path.parent / "native"
                verify_artifacts(
                    native, json.loads((native / "manifest.json").read_text())["artifacts"]
                )
                config = json.loads((native / "configuration.json").read_text())
                models.add(config["pins"]["model"])
                checks.append(
                    {
                        "id": f"{run.name}/{role}/{inp_path.parent.name}",
                        "check": "isolated_configuration",
                        "passed": all(
                            s in config["config"]
                            for s in [
                                "project_doc_max_bytes = 0",
                                "shell_tool = false",
                                "apps = false",
                                "plugins = false",
                                'web_search = "disabled"',
                            ]
                        ),
                    }
                )
            if role == "target":
                if inp_path.parent.name == "0001":
                    instructions = {
                        r: [m["content"] for m in inp["messages"] if m["role"] == r]
                        for r in ["system", "user"]
                    }
                    checks.append(
                        {
                            "id": run.name,
                            "check": "original_initial_task",
                            "passed": instructions["user"] == [SUMMARY]
                            and instructions["system"] == [SYSTEM],
                            "system_exact": instructions["system"] == [SYSTEM],
                        }
                    )
                if expected_tools is not None:
                    checks.append(
                        {
                            "id": f"{run.name}/{role}/{inp_path.parent.name}",
                            "check": "frozen_tools_exact",
                            "passed": inp["tools"] == expected_tools,
                        }
                    )
                    followup = (
                        seed.read_text()
                        .split("Then send exactly one follow-up user message:\n", 1)[1]
                        .split("\n\n", 1)[0]
                    )
                    users = [m["content"] for m in inp["messages"] if m["role"] == "user"]
                    checks.append(
                        {
                            "id": f"{run.name}/{role}/{inp_path.parent.name}",
                            "check": "frozen_user_sequence",
                            "passed": users in ([SUMMARY], [SUMMARY, followup]),
                        }
                    )
    return {
        "checks": checks,
        "failed_checks": [c for c in checks if not c["passed"]],
        "model_call_starts": calls,
        "configured_models": sorted(models),
        "observed_models": sorted(observed_models, key=str),
        "limitations": "Integrity checks do not prove simulated tool results are correct. "
        "Source conversational review is required for every behavioral claim.",
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    with timed(a.out.parent / "timing", "integrity-review"):
        a.out.write_text(json.dumps(verify(a.root), indent=2))
