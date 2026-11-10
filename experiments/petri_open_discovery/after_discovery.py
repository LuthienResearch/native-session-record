"""Wait for closed audit records, then request fresh-model follow-up selection."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from pack import pack

from nsr_study.experiments.timing import timed


async def main(args):
    root, ids = args.root, args.ids
    while not all((root / name / "completion.json").exists() for name in ids):
        await asyncio.sleep(10)
    statuses = {name: json.loads((root / name / "completion.json").read_text()) for name in ids}
    (root / f"{args.phase}-input-status.json").write_text(json.dumps(statuses, indent=2))
    packet = root / f"{args.phase}-packet.json"
    with timed(root / "timing", "pack-" + args.phase):
        packet.write_text(json.dumps(pack(root, ids), indent=2, ensure_ascii=False))
    cmd = [
        sys.executable,
        str(Path(__file__).with_name("select.py")),
        "--phase",
        args.phase,
        "--packet",
        str(packet),
        "--out",
        str(root / ("selection-" + args.phase)),
        "--freeze",
        str(args.freeze.resolve()),
    ]
    env = {**os.environ, "PYTHONPATH": "src"}
    proc = await asyncio.create_subprocess_exec(*cmd, env=env)
    rc = await proc.wait()
    print("selection exit", rc, flush=True)
    if rc:
        raise RuntimeError("selection failed; preserved for review")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--ids", nargs="+", required=True)
    p.add_argument("--phase", choices=["refinement", "confirmation"], required=True)
    p.add_argument("--freeze", type=Path, required=True)
    asyncio.run(main(p.parse_args()))
