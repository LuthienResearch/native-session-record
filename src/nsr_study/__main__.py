"""Command line: ``uv run python -m nsr_study <command>``.

Implemented: ``p0b`` (classifier validation report, ROADMAP V4). The other commands in
README §9 are planned, not implemented.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from nsr_study.classifier.validation import DEFAULT_RECORDINGS, DEFAULT_REPORT, write_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study")
    sub = parser.add_subparsers(dest="command", required=True)
    p0b = sub.add_parser("p0b", help="classifier validation on the pseudo-agent recordings")
    p0b.add_argument("--recordings", type=Path, default=DEFAULT_RECORDINGS)
    p0b.add_argument("--out", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args(argv)

    results = write_report(args.recordings, args.out)
    for r in results:
        print(f"{'correct  ' if r.correct else 'INCORRECT'} {r.name}")
    correct = sum(r.correct for r in results)
    print(f"p0b: {correct}/{len(results)} scenarios correct; report: {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
