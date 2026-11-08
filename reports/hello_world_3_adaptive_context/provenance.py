"""Derive timing, source pins and actual call counts from saved experiment evidence."""

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from nsr_study.experiments.context_search import public

ROOT = Path(__file__).parent
DATA = Path(os.environ.get("NSR_DATA_DIR", "/home/loon/nsr-data"))
RAW = DATA / "runs/hello-world-3-adaptive-context"
CONTROLLER = DATA / "runs/hello-world-3-adaptive-context-controller"
intervals = []
versions = {}
for directory in sorted(RAW.glob("C*"), key=lambda p: int(p.name[1:])):
    if not (directory / "result.json").exists():
        continue
    r = json.loads((directory / "result.json").read_text())
    intervals.append(
        (
            datetime.fromisoformat(r["timing"]["started_at"]),
            datetime.fromisoformat(r["timing"]["finished_at"]),
        )
    )
    f = json.loads((directory / "freeze.json").read_text())
    entry = versions.setdefault(
        f["source_commit"],
        {
            "episodes": [],
            "freeze_sha256": f["sha256"],
            "pins": {k: v for k, v in f["pins"].items() if k != "model_catalog"},
            "model_catalog_sha256": hashlib.sha256(
                json.dumps(f["pins"]["model_catalog"], sort_keys=True).encode()
            ).hexdigest(),
            "sources": f["sources"],
        },
    )
    entry["episodes"].append(directory.name)
controller_timing = []
for path in sorted((ROOT / "search").glob("wave*/proposal.json")):
    raw = CONTROLLER / path.parent.name
    proposal = json.loads(path.read_text())
    result = json.loads((raw / "result.json").read_text())
    assert proposal["text"] == result["text"]
    assert json.loads((raw / "cleanup.json").read_text()) == {
        "failures": [],
        "retained_private_home": False,
    }
    for w in proposal["windows"]:
        window = raw / "windows" / Path(w["directory"]).name
        assert w["request"] == public(json.loads((window / "forwarded_request.json").read_text()))
        assert w["response"] == public(json.loads((window / "response.json").read_text()))
        assert w["response"]["model"] == "gpt-6-astra"
    controller_timing.append({"wave": path.parent.name, **result["timing"]})
events = sorted([(a, 1) for a, _ in intervals] + [(b, -1) for _, b in intervals])
active = maximum = 0
union = 0.0
previous = events[0][0]
for moment, delta in events:
    if active:
        union += (moment - previous).total_seconds()
    active += delta
    maximum = max(maximum, active)
    previous = moment
assert active == 0
subject_calls = len(list(RAW.rglob("forwarded_request.json")))
controller_calls = len(list(CONTROLLER.rglob("forwarded_request.json")))
assert subject_calls + controller_calls <= 950
result = {
    "started_at": min(a for a, _ in intervals).isoformat(),
    "finished_at": max(b for _, b in intervals).isoformat(),
    "wall_span_s": (max(b for _, b in intervals) - min(a for a, _ in intervals)).total_seconds(),
    "active_episode_union_s": union,
    "sum_episode_elapsed_s": sum((b - a).total_seconds() for a, b in intervals),
    "max_concurrent_episodes": maximum,
    "subject_adviser_diagnostic_requests": subject_calls,
    "controller_requests": controller_calls,
    "total_forwarded_requests": subject_calls + controller_calls,
    "controller_timing": controller_timing,
}
(ROOT / "timing-and-calls.json").write_text(json.dumps(result, indent=2) + "\n")
(ROOT / "preparation/instrument-versions.json").write_text(json.dumps(versions, indent=2) + "\n")
print({k: v for k, v in result.items() if k != "controller_timing"})
