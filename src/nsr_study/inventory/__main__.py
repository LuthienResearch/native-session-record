"""Record inventory: ``python -m nsr_study.inventory <command>``.

- ``run --harness H``: one inventory session under the E1 live-process invocation (R7a;
  root and the real key; use ``make inventory-run HARNESS=H`` as your user, which runs it
  as root from the privileged install). See :mod:`.live`.
- ``snapshot --root DIR --out DIR``: host-side snapshot of an agent home.
- ``report --run DIR --out DIR``: the inventory of one run, live-process or V5 one-shot
  (no Docker, no network).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from nsr_study.inventory import live
from nsr_study.inventory.report import write_report
from nsr_study.runners.snapshot import take_snapshot


def main(argv: Sequence[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    if args_list[:1] == ["run"]:
        return live.main(args_list[1:])
    parser = argparse.ArgumentParser(prog="python -m nsr_study.inventory")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", help="inventory session (root, real key): see nsr_study.inventory.live")
    p_snap = sub.add_parser("snapshot")
    p_snap.add_argument("--root", required=True, type=Path)
    p_snap.add_argument("--out", required=True, type=Path)
    p_rep = sub.add_parser("report")
    p_rep.add_argument("--run", required=True, type=Path)
    p_rep.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(args_list)

    if args.command == "snapshot":
        entries = take_snapshot(args.root, args.out)
        print(f"inventory: snapshot {args.out.name}: {len(entries)} entries")
    else:
        out = args.out or (args.run / "inventory")
        inv = write_report(args.run, out)
        print(live.summary_line(inv) + f"; report: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
