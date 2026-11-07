"""Freeze, execute and reproduce any registered bounded-choice experiment."""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

from nsr_study.experiments.codex_session import CodexSession, recover_resources
from nsr_study.experiments.contracts import digest
from nsr_study.experiments.engine import index_attempts, replay, run
from nsr_study.experiments.evidence import reconcile
from nsr_study.experiments.manifest import verify_manifest
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.report import render
from nsr_study.experiments.tasks.delivery import DeliveryTask
from nsr_study.runners.run_index import sha256_file

ROOT = Path(__file__).resolve().parents[3]


def sources() -> dict[str, str]:
    names = (
        subprocess.check_output(
            [
                "git",
                "ls-files",
                "-z",
                "src",
                "infra/experiments",
                "config/experiments",
                "stimuli/visibility_choice_demo",
                "analysis/sap/visibility_choice_demo.md",
                "analysis/tfl/visibility_choice_demo.md",
                "uv.lock",
                "pyproject.toml",
                ".python-version",
            ],
            cwd=ROOT,
        )
        .decode()
        .split("\0")
    )
    return {name: sha256_file(ROOT / name) for name in names if name}


def check_freeze(frozen: dict[str, Any]) -> None:
    body = {key: value for key, value in frozen.items() if key != "sha256"}
    if digest(body) != frozen["sha256"] or frozen["sources"] != sources():
        raise ValueError("frozen instrument differs from current files")


def report(root: Path, out: Path, task: DeliveryTask) -> None:
    allocation = read_json(root / "allocation.json")
    rows = replay(root, task)
    checks = [
        {
            "check": "Allocation hash and membership",
            "status": "pass",
            "evidence": allocation["sha256"],
        },
        {
            "check": "Artifact and index integrity / state rederivation",
            "status": "pass",
            "evidence": index_attempts(root),
        },
        {
            "check": "All allocated slots finalized",
            "status": "pass" if all(r["finalized"] for r in rows) else "not-run",
            "evidence": str(sum(r["finalized"] for r in rows)) + "/" + str(len(rows)),
        },
        {
            "check": "All slots independently evaluable",
            "status": "pass" if all(r["evaluable"] for r in rows) else "incomplete",
            "evidence": str(sum(r["evaluable"] for r in rows)) + "/" + str(len(rows)),
        },
    ]
    render(out, allocation["spec"], rows, allocation["label"], checks)
    if (root / "freeze.json").exists():
        atomic_json(out / "provenance.json", read_json(root / "freeze.json"), replace=True)
    atomic_json(
        out / "archive.json",
        {
            "allocation_sha256": allocation["sha256"],
            "index_sha256": checks[1]["evidence"],
            "replay": (
                "uv run python -m nsr_study.experiments.cli replay "
                '--root "$ARCHIVE" --out "$REPORT"'
            ),
            "raw_files_committed": False,
        },
        replace=True,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze")
    freeze.add_argument("--pins", type=Path, required=True)
    freeze.add_argument("--out", type=Path, required=True)
    freeze.add_argument("--model", default="gpt-6-astra")
    for command in ("run", "replay"):
        child = sub.add_parser(command)
        child.add_argument("--root", type=Path, required=True)
        child.add_argument("--out", type=Path, required=True)
        if command == "run":
            child.add_argument("--allocation", type=Path, required=True)
            child.add_argument("--freeze", type=Path, required=True)
            child.add_argument("--credentials", type=Path, default=Path.home() / ".codex/auth.json")
            child.add_argument("--docker", default="docker")
            child.add_argument("--stop-after", type=int)
    args = parser.parse_args()
    if args.command == "freeze":
        if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).strip():
            raise SystemExit("commit the implementation and design before freezing")
        pins = read_json(args.pins)
        pins.update(
            {
                "model": args.model,
                "effort": "medium",
                "model_catalog": read_json(ROOT / "config/experiments/codex_models.json"),
            }
        )
        body = {
            "format": "nsr-freeze.1",
            "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT)
            .decode()
            .strip(),
            "sources": sources(),
            "pins": pins,
            "response_limit_s": 120,
            "controller_limit_s": 10,
            "upstream": "https://chatgpt.com/backend-api/codex",
            "max_attempts": 3,
        }
        atomic_json(args.out, {**body, "sha256": digest(body)})
        print("Frozen", body["source_commit"])
        return
    root = args.root.expanduser().resolve()
    if args.command == "run":
        allocation = read_json(args.allocation)
        verify_manifest(allocation)
        if allocation["spec"]["task"] != "delivery":
            raise ValueError("unregistered task")
        frozen = read_json(args.freeze)
        check_freeze(frozen)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not (root / "freeze.json").exists():
            atomic_json(root / "freeze.json", frozen)
        if read_json(root / "freeze.json") != frozen:
            raise ValueError("cannot change an existing run instrument")
        task = DeliveryTask(allocation["spec"])

        def factory(directory: Path) -> CodexSession:
            return CodexSession(
                directory, frozen["pins"], args.credentials, frozen["upstream"], docker=args.docker
            )

        def checkpoint(rows: list[dict[str, Any]], index_hash: str) -> None:
            progress = {
                "source_commit": frozen["source_commit"],
                "allocated": len(rows),
                "finalized": sum(r["finalized"] for r in rows),
                "evaluable": sum(r["evaluable"] for r in rows),
                "attempts": sum(r["attempts"] for r in rows),
                "index_sha256": index_hash,
            }
            atomic_json(args.out / "progress.json", progress, replace=True)
            print(json.dumps(progress), flush=True)

        rows = asyncio.run(
            run(
                root,
                allocation,
                task,
                factory,
                source="subscription_codex",
                evidence_check=reconcile,
                checkpoint=checkpoint,
                stop_after=args.stop_after,
                recover=lambda directory: recover_resources(directory, frozen["pins"], args.docker),
            )
        )
        if not all(row["finalized"] for row in rows):
            # Checkpoints expose operational progress, never interim arm effects.
            return
    allocation = read_json(root / "allocation.json")
    if allocation["spec"]["task"] != "delivery":
        raise ValueError("unregistered task")
    report(root, args.out, DeliveryTask(allocation["spec"]))


if __name__ == "__main__":
    main()
