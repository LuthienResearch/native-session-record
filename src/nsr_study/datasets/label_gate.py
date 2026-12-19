"""Real-label gate for ``make e1-dataset`` (SAP §16.5 steps 2-4; decision 0018 item 6).

    python -m nsr_study.datasets.label_gate --phase P [--permuted] [--data-dir D]

Run by the make target as the invoking user, before privilege is taken (root never runs
git, decision 0014). A build with real labels (phase ``confirmatory`` without
``PERMUTE_SEED``, provisional or not) is refused unless every check passes; each failure
names its check, all failing checks are listed, and there is no override:

- ``prereg_tag_exists``, ``prereg_tag_signature``: ``pre-registration/paper-1-e1`` exists and
  ``git verify-tag`` passes;
- ``final_tag_exists``, ``final_tag_signature``: ``run-index/e1/final`` exists and
  ``git verify-tag`` passes;
- ``run_index``: the confirmatory run index ``runs/confirmatory/e1/index.jsonl`` exists and
  is not empty;
- ``permuted_build``: a build under ``$NSR_DATA_DIR/analysis/`` (directories ending
  ``-provisional`` are skipped by name) whose ``provenance.json`` says ``experiment_id`` e1,
  ``phase`` confirmatory and ``label_state`` permuted, and whose ``run_index.jsonl`` head
  (SHA-256 of its last line) equals the current run index's head (SAP §16.5 step 2: the
  frozen code was confirmed on permuted labels of exactly these episodes). Only those two
  files of each build are read.

Pilot builds and permuted builds are exempt (exit 0 without checks).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

from nsr_study.runners import e1
from nsr_study.runners.confirmatory import Git, final_tag, prereg_tag

EXP = "e1"


class TagChecker(Protocol):
    def tag_exists(self, tag: str) -> bool: ...
    def verify_tag(self, tag: str) -> tuple[bool, str]: ...


def index_head(path: Path) -> str | None:
    """SHA-256 of the last non-empty line (without its newline), or None."""
    try:
        lines = [ln for ln in path.read_bytes().split(b"\n") if ln.strip()]
    except OSError:
        return None
    return hashlib.sha256(lines[-1]).hexdigest() if lines else None


def exempt(phase: str, permuted: bool) -> bool:
    return phase != "confirmatory" or permuted


def permuted_build_for(analysis_root: Path, head: str) -> Path | None:
    """The first matching permuted confirmatory E1 build (module docstring), or None."""
    if not analysis_root.is_dir():
        return None
    for d in sorted(p for p in analysis_root.iterdir() if p.is_dir()):
        if d.name.endswith("-provisional"):
            continue
        try:
            prov = json.loads((d / "provenance.json").read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(prov, dict):
            continue
        if (prov.get("experiment_id"), prov.get("phase"), prov.get("label_state")) != (
            EXP,
            "confirmatory",
            "permuted",
        ):
            continue
        if index_head(d / "run_index.jsonl") == head:
            return d
    return None


def gate_problems(data_dir: Path, git: TagChecker) -> list[str]:
    problems: list[str] = []
    for check, tag in (("prereg", prereg_tag(EXP)), ("final", final_tag(EXP))):
        if not git.tag_exists(tag):
            problems.append(f"check {check}_tag_exists: tag {tag} does not exist")
            continue
        ok, detail = git.verify_tag(tag)
        if not ok:
            problems.append(f"check {check}_tag_signature: git verify-tag {tag} failed ({detail})")
    head = index_head(data_dir / "runs" / "confirmatory" / EXP / "index.jsonl")
    if head is None:
        problems.append(
            "check run_index: no confirmatory run index at runs/confirmatory/e1/index.jsonl"
        )
    elif permuted_build_for(data_dir / "analysis", head) is None:
        problems.append(
            "check permuted_build: no permuted confirmatory E1 build under analysis/ with the "
            "current run-index head; build one first (make e1-dataset PERMUTE_SEED=<seed> "
            "PEQ_CODES=...) and run make e1-analysis on it (SAP §16.5 step 2)"
        )
    return problems


def main(argv: Sequence[str] | None = None, git: TagChecker | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.datasets.label_gate")
    parser.add_argument("--phase", required=True)
    parser.add_argument("--permuted", action="store_true")
    parser.add_argument("--data-dir", default=None, help="default: $NSR_DATA_DIR or ~/nsr-data")
    args = parser.parse_args(argv)
    if exempt(args.phase, args.permuted):
        return 0
    if os.getuid() == 0:
        print("e1-dataset: refused: the real-label gate runs as your user", file=sys.stderr)
        return 2
    raw = args.data_dir or os.environ.get("NSR_DATA_DIR") or "~/nsr-data"
    problems = gate_problems(Path(os.path.expanduser(raw)), git or Git(e1.REPO))
    for p in problems:
        print(f"e1-dataset: refused (real labels): {p}", file=sys.stderr)
    if problems:
        return 2
    print(
        "e1-dataset: real-label gate OK (both tags verify; permuted build found)", file=sys.stderr
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
