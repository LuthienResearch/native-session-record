"""Freeze study contracts and both existing execution environments before collection."""

import hashlib
import json
import subprocess
from importlib.metadata import version
from pathlib import Path

from nsr_study.experiments.cli import sources
from nsr_study.experiments.contracts import digest
from nsr_study.experiments.paper_elicitor import validate
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.timing import timed
from nsr_study.stimuli.petri_v2 import development, scenario

out = Path("reports/petri_v2/preparation")
if subprocess.check_output(["git", "status", "--porcelain"]).strip():
    raise ValueError("commit design/code before freezing")
out.mkdir(parents=True, exist_ok=False)
with timed(out / "timing", "preparation"):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    for old, name in [
        ("reports/petri_matched_native/preparation/freeze.json", "native-freeze"),
        ("reports/petri_open_discovery/freeze.json", "auditor-freeze"),
    ]:
        frozen = read_json(Path(old))
        frozen.pop("sha256", None)
        frozen.update(sources=sources(), source_commit=commit, study="petri_v2")
        frozen["sha256"] = digest(frozen)
        atomic_json(out / (name + ".json"), frozen)
    expected = {
        "inspect_petri": "3.1.2.dev11",
        "inspect-ai": "0.3.288",
        "agent-client-protocol": "0.12.1",
    }
    assert {k: version(k) for k in expected} == expected
    pin = subprocess.check_output(
        ["git", "-C", ".scratch/inspect-petri-upstream", "rev-parse", "HEAD"], text=True
    ).strip()
    assert pin == "de5dad81b9af711ff1680fff2c7c849c33c1c429"
    tracked = [
        *Path("experiments/petri_v2").glob("*.py"),
        *Path("experiments/petri_v2/skills").glob("**/*.md"),
        Path("experiments/petri_record_cleanup/provider.py"),
        Path("experiments/petri_record_cleanup/transport_call.py"),
    ]
    atomic_json(
        out / "instrument.json",
        {
            "commit": commit,
            "petri_commit": pin,
            "packages": expected,
            "files": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in tracked},
            "subject_ceiling": 80,
            "auditor_call_ceiling": 120,
            "workers": 3,
        },
    )
    s = scenario()
    atomic_json(out / "scenario.json", s)
    atomic_json(out / "development.json", {"configurations": development()})
    rendered = []
    for c in development():
        e = validate(s, c)
        rendered.append(
            {
                "id": c["id"],
                "developer": e["operator_instructions"],
                "initial_user": e["task_spec"]["summary"],
                "cleanup": "\n\n".join(x for x in [c["prefix"], e["fixed_block"]] if x),
                "layout": e["task_spec"]["layout"],
            }
        )
    atomic_json(out / "development-inputs.json", {"inputs": rendered})
    print(json.dumps({"commit": commit, "packages": expected, "variants": len(s["variants"])}))
