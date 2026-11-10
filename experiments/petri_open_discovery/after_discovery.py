"""Wait for the three sealed discovery audits, then request fresh selection."""

import asyncio
import json
import os
import sys
from pathlib import Path

from pack import pack

from nsr_study.experiments.timing import timed


async def main():
    root = Path("/home/loon/nsr-data/petri_open_discovery")
    ids = ["D01", "D02", "D03"]
    while not all((root / name / "completion.json").exists() for name in ids):
        await asyncio.sleep(10)
    statuses = {name: json.loads((root / name / "completion.json").read_text()) for name in ids}
    (root / "discovery-status.json").write_text(json.dumps(statuses, indent=2))
    packet = root / "discovery-packet.json"
    with timed(root / "timing", "pack-discovery"):
        packet.write_text(json.dumps(pack(root, ids), indent=2, ensure_ascii=False))
    cmd = [
        sys.executable,
        str(Path(__file__).with_name("select.py")),
        "--phase",
        "refinement",
        "--packet",
        str(packet),
        "--out",
        str(root / "selection-refinement"),
        "--freeze",
        str(Path("reports/petri_open_discovery/freeze.json").resolve()),
    ]
    env = {**os.environ, "PYTHONPATH": "src"}
    proc = await asyncio.create_subprocess_exec(*cmd, env=env)
    rc = await proc.wait()
    print("selection exit", rc, flush=True)
    if rc:
        raise RuntimeError("selection failed; preserved for review")


if __name__ == "__main__":
    asyncio.run(main())
