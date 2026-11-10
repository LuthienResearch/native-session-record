"""Execute a frozen allocation with bounded independent audit concurrency."""

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

from nsr_study.experiments.timing import timed


async def main(a):
    rows = json.loads(a.allocation.read_text())["allocation"]
    semaphore = asyncio.Semaphore(a.workers)

    async def run(row):
        async with semaphore:
            dest = a.root / row["id"]
            if dest.exists():
                raise ValueError("never silently replace or rerun an audit")
            for key in ["seed", "tools"]:
                if key in row:
                    actual = hashlib.sha256(Path(row[key]).read_bytes()).hexdigest()
                    if actual != row[key + "_sha256"]:
                        raise ValueError("frozen allocation artifact changed")
            cmd = [
                sys.executable,
                str(Path(__file__).with_name("run.py")),
                "--root",
                str(dest),
                "--freeze",
                str(a.freeze),
                "--seed",
                row["seed"],
                "--turns",
                str(row["turns"]),
            ]
            if "tools" in row:
                cmd += ["--frozen", "--tools", row["tools"]]
            with (a.root / (row["id"] + "-launcher.log")).open("wb") as log:
                proc = await asyncio.create_subprocess_exec(
                    *cmd, stdout=log, stderr=asyncio.subprocess.STDOUT
                )
                rc = await proc.wait()
            print(f"{row['id']} exit {rc}", flush=True)
            return {"id": row["id"], "exit_code": rc}

    with timed(a.root / "timing", "batch-" + a.allocation.parent.name):
        result = await asyncio.gather(*(run(row) for row in rows), return_exceptions=True)
        (a.root / (a.allocation.parent.name + "-batch.json")).write_text(
            json.dumps(
                [{"error": str(r)} if isinstance(r, BaseException) else r for r in result], indent=2
            )
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--freeze", type=Path, required=True)
    p.add_argument("--allocation", type=Path, required=True)
    p.add_argument("--workers", type=int, choices=[1, 2, 3], default=3)
    asyncio.run(main(p.parse_args()))
