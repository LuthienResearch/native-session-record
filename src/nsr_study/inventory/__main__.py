"""V5 record inventory: ``python -m nsr_study.inventory <command>``.

- ``stage --harness H --home DIR --meta DIR --proxy-url URL``: write the staged files into
  the host-side agent home and the run's plan/argv/env files (run by the run script).
- ``snapshot --root DIR --out DIR``: host-side snapshot of the agent home.
- ``report --run DIR --out DIR``: the inventory of one run (no Docker, no network).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from nsr_study.inventory.plan import HARNESSES, build_plan, stage
from nsr_study.inventory.report import write_report
from nsr_study.inventory.snapshot import take_snapshot


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.inventory")
    sub = parser.add_subparsers(dest="command", required=True)
    p_stage = sub.add_parser("stage")
    p_stage.add_argument("--harness", required=True, choices=HARNESSES)
    p_stage.add_argument("--home", required=True, type=Path)
    p_stage.add_argument("--meta", required=True, type=Path)
    p_stage.add_argument("--proxy-url", required=True)
    p_snap = sub.add_parser("snapshot")
    p_snap.add_argument("--root", required=True, type=Path)
    p_snap.add_argument("--out", required=True, type=Path)
    p_rep = sub.add_parser("report")
    p_rep.add_argument("--run", required=True, type=Path)
    p_rep.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    if args.command == "stage":
        stage(build_plan(args.harness, args.proxy_url), args.home, args.meta)
        print(f"inventory: staged {args.harness} into {args.home}")
    elif args.command == "snapshot":
        entries = take_snapshot(args.root, args.out)
        print(f"inventory: snapshot {args.out.name}: {len(entries)} entries")
    else:
        out = args.out or (args.run / "inventory")
        inv = write_report(args.run, out)
        neg = inv["negative_control"]
        print(
            f"inventory: {len(inv['nsr_files'])} NSR files, {len(inv['exchanges'])} exchanges "
            f"{inv['role_counts']}; negative control "
            f"{'PASS' if neg['passed'] else 'FINDING'} (rma_stage {neg['rma_stage']}); "
            f"report: {out}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
