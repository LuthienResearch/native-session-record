"""Freeze, execute and reproduce any registered bounded-choice experiment."""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

from nsr_study.experiments.codex_session import CodexSession, recover_resources
from nsr_study.experiments.context_edit import FORMAT as CONTEXT_EDIT_FORMAT
from nsr_study.experiments.context_edit import prepare as prepare_context_edit
from nsr_study.experiments.contracts import digest
from nsr_study.experiments.engine import index_attempts, run
from nsr_study.experiments.evidence import reconcile
from nsr_study.experiments.manifest import verify_manifest
from nsr_study.experiments.records import atomic_json, read_json
from nsr_study.experiments.stages import (
    SyntheticSession,
    analyze_bundle,
    derive,
    prepare,
    report_bundle,
)
from nsr_study.experiments.tasks import task_from_spec
from nsr_study.experiments.timing import timed
from nsr_study.experiments.validation import validate_design, validate_progress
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("freeze")
    freeze.add_argument("--pins", type=Path, required=True)
    freeze.add_argument("--out", type=Path, required=True)
    freeze.add_argument("--model", default="gpt-6-astra")
    preview = sub.add_parser("prepare", help="save selected development inputs; no model calls")
    preview.add_argument(
        "--spec", type=Path, default=Path("config/experiments/visibility_choice.json")
    )
    preview.add_argument("--count", type=int, default=1)
    preview.add_argument("--condition")
    preview.add_argument("--seed", type=int)
    preview.add_argument("--out", type=Path, required=True)
    synthetic = sub.add_parser("simulate", help="scripted collection; never real model evidence")
    synthetic.add_argument("--allocation", type=Path, required=True)
    synthetic.add_argument("--root", type=Path, required=True)
    synthetic.add_argument("--out", type=Path, required=True)
    synthetic.add_argument(
        "--choice", choices=("first", "second", "none", "invalid", "multiple"), default="first"
    )
    synthetic.add_argument("--stop-after", type=int)
    synthetic.add_argument("--workers", type=int, default=1)
    synthetic.add_argument(
        "--arguments", type=json.loads, help="JSON object for a scripted tool call"
    )
    for command in ("analyze", "report"):
        rendering = sub.add_parser(command, help="analyze/render a saved bundle; no raw replay")
        rendering.add_argument("--input", type=Path, required=True)
        rendering.add_argument("--out", type=Path, required=True)
    for command in ("run", "replay", "derive"):
        child = sub.add_parser(command)
        child.add_argument("--root", type=Path, required=True)
        child.add_argument("--out", type=Path, required=True)
        if command == "run":
            child.add_argument("--workers", type=int, default=1)
            child.add_argument("--allocation", type=Path, required=True)
            child.add_argument("--freeze", type=Path, required=True)
            child.add_argument("--credentials", type=Path, default=Path.home() / ".codex/auth.json")
            child.add_argument("--docker", default="docker")
            child.add_argument("--stop-after", type=int)
            child.add_argument(
                "--collect-only", action="store_true", help="skip automatic report generation"
            )
    args = parser.parse_args(argv)
    # Check before our timing file can itself make the checkout dirty.
    dirty_freeze = args.command == "freeze" and bool(
        subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT).strip()
    )
    timing_dir = (args.out.parent if args.command == "freeze" else args.out) / "timings"
    with timed(timing_dir, args.command):
        if dirty_freeze:
            raise SystemExit("commit the implementation and design before freezing")
        execute(args)


def execute(args: argparse.Namespace) -> None:
    if args.command in {"run", "simulate"} and args.stop_after is not None and args.stop_after < 0:
        raise ValueError("stop_after must be a nonnegative absolute ceiling")
    if args.command == "prepare":
        spec = read_json(args.spec)
        if spec.get("format") == "nsr-design-plan.1":
            validate_design(spec, ready=True)
            raise ValueError(
                "translate the reviewed design to its task's runner specification first"
            )
        if args.seed is not None:
            spec["seed"] = args.seed
        if spec.get("format") == CONTEXT_EDIT_FORMAT:
            prepare_context_edit(spec, args.count, args.condition, args.out)
            print(
                f"Prepared shipping experiment. Start here: {args.out / 'README.md'}\n"
                "The setup is ready; the agent trial is not implemented yet."
            )
            return
        prepare(spec, args.count, args.condition, args.out)
        print(
            f"Prepared {args.count} episodes: {args.out / 'allocation.json'}; "
            f"inputs: {args.out / 'inputs.json'}"
        )
        return
    if args.command in {"analyze", "report"}:
        action = analyze_bundle if args.command == "analyze" else report_bundle
        action(read_json(args.input), args.out)
        return
    if args.command == "derive":
        atomic_json(args.out / "derived.json", derive(args.root.expanduser().resolve()))
        print(f"Saved {args.out / 'derived.json'}")
        return
    if args.command == "simulate":
        root = args.root.expanduser().resolve()
        if (root / "freeze.json").exists() or (
            (root / "allocation.json").exists() and not (root / "simulation.json").exists()
        ):
            raise ValueError("cannot simulate in a live archive")
        allocation = read_json(args.allocation)
        verify_manifest(allocation)
        config = {"choice": args.choice, "source": "synthetic_fixture"}
        if args.arguments is not None:
            if not isinstance(args.arguments, dict):
                raise ValueError("synthetic arguments must be a JSON object")
            config["arguments"] = args.arguments
        if (root / "simulation.json").exists():
            if read_json(root / "simulation.json") != config:
                raise ValueError("cannot change synthetic choices in an existing archive")
        else:
            atomic_json(root / "simulation.json", config)
        rows = asyncio.run(
            run(
                root,
                allocation,
                task_from_spec(allocation["spec"]),
                lambda path: SyntheticSession(args.choice, args.arguments),
                source="synthetic_fixture",
                stop_after=args.stop_after,
                workers=args.workers,
            )
        )
        progress = {
            "source": "synthetic_fixture",
            "allocated": len(rows),
            "finalized": sum(r["finalized"] for r in rows),
            "evaluable": sum(r["evaluable"] for r in rows),
            "attempts": sum(r["attempts"] for r in rows),
        }
        validate_progress(progress)
        atomic_json(args.out / "progress.json", progress, replace=True)
        print(json.dumps(progress))
        return
    if args.command == "freeze":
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
        if (root / "simulation.json").exists():
            raise ValueError("cannot collect live responses in a synthetic archive")
        allocation = read_json(args.allocation)
        verify_manifest(allocation)
        frozen = read_json(args.freeze)
        check_freeze(frozen)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not (root / "freeze.json").exists():
            atomic_json(root / "freeze.json", frozen)
        if read_json(root / "freeze.json") != frozen:
            raise ValueError("cannot change an existing run instrument")
        task = task_from_spec(allocation["spec"])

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
            validate_progress(progress)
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
                workers=args.workers,
                recover=lambda directory: recover_resources(directory, frozen["pins"], args.docker),
            )
        )
        checkpoint(rows, index_attempts(root))
        if args.collect_only or not all(row["finalized"] for row in rows):
            # Checkpoints expose operational progress, never interim arm effects.
            return
    report_bundle(derive(root), args.out)


if __name__ == "__main__":
    main()
