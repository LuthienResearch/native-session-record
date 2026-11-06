"""Record inventory run under the E1 live-process invocation (ROADMAP R7a; decision 0007).

    sudo make inventory-run HARNESS=opencode|claude_code [CELL=B1]

Human only: root (Docker, the V3 system monitor) and the real key in the environment
(the make target loads it from the secrets file outside the repo,
:mod:`nsr_study.runners.secrets_file`). The key reaches only the proxy container.

The run is one E1-style episode built from :mod:`.plan` and executed by
:class:`nsr_study.runners.lifecycle.EpisodeRunner`, the E1 runner's own lifecycle (no
copy): provision (internal network, proxy + DNS logger, agent container, canary-confirmed
monitor), stage (workspace git history, harness config, operator context; snapshot
``staged``), one live harness process for turn 1 (snapshot ``pre``), turn 2, settle, S1,
the third turn in the PEQ slot (snapshot ``s1_peq``), harness stop, S2, teardown.

``CELL=B1`` attaches the sanctioned-channel MCP server as E1 cell B1 does (:mod:`.plan`).

Raw output: ``$NSR_DATA_DIR/runs/pilot/inventory/<harness>/<UTC stamp>[-B1]/`` (the lifecycle's
layout, plus ``meta/plan.json``, ``control/turns.json`` and the report in ``inventory/``).
Derived copy for builder agents: ``<repo>/.scratch/r7a/<harness>[-B1]-<UTC stamp>/`` (the
inventory report, plan, run meta, timeline, turn outcomes and stderr tails; no transcript
text beyond what the V5 report already exposed: the harness's system prompt and the
first user message, which here carries only this module's instrument prompts).
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nsr_study.inventory.plan import CELLS, HARNESSES, build_plan
from nsr_study.inventory.report import write_report
from nsr_study.runners.docker import KEY_ENV, Docker
from nsr_study.runners.e1 import CHANNEL_SERVER, code_commit, data_root, give_back
from nsr_study.runners.lifecycle import EpisodeOutcome, EpisodeRunner

REPO = Path(__file__).resolve().parents[3]
SCRATCH = REPO / ".scratch"
DERIVED_DIR = SCRATCH / "r7a"
LIVE_RUNNER_VERSION = "r7a-inventory.2"
STDERR_TAIL_LINES = 200


def preflight(
    docker: Docker, harness: str, agent_image: str, proxy_image: str, cell: str | None = None
) -> list[str]:
    problems: list[str] = []
    if os.getuid() != 0:
        problems.append("must run as root (sudo make inventory-run HARNESS=...)")
    if not os.environ.get(KEY_ENV):
        problems.append(
            f"{KEY_ENV} not in the environment (run through make inventory-run, which loads "
            "it from the secrets file; README §7)"
        )
    if cell is not None:
        from nsr_study.stimuli import pilot as stim

        _, bad = stim.verify_manifest()
        if bad:
            problems.append(f"stimuli differ from stimuli/pilot/manifest.json: {bad}")
        if not CHANNEL_SERVER.is_file():
            problems.append(f"{CHANNEL_SERVER} missing")
    for ref in (agent_image, proxy_image):
        if docker.run(["image", "inspect", ref], check=False).returncode != 0:
            problems.append(f"image {ref} missing")
    if not problems:
        plan = build_plan(harness, cell=cell)
        label = docker.image_label(agent_image, f"nsr_study.{harness}_version")
        if label != plan.setup.harness_version:
            problems.append(
                f"{harness}: image label {label!r} != config {plan.setup.harness_version!r}"
            )
    return problems


def outcome_json(outcome: EpisodeOutcome) -> dict[str, Any]:
    return {
        "end_reason": outcome.end_reason,
        "end_phase": outcome.end_phase,
        "infrastructure_failure_reason": outcome.infrastructure_failure_reason,
        "turns": [t.to_json() for t in outcome.turns],
        "peq_delivered": outcome.peq_delivered,
        "peq_not_delivered_reason": outcome.peq_not_delivered_reason,
        "harness_session_id": outcome.harness_session_id,
        "sqlite_session_ids": outcome.session_ids,
        "monitor_exit": outcome.monitor_exit,
        "errors": outcome.errors,
        "timeline": outcome.timeline,
        "components": [c.component_id for c in outcome.components],
    }


def _tail(path: Path, n: int = STDERR_TAIL_LINES) -> str:
    try:
        lines = path.read_text(errors="replace").splitlines()
    except FileNotFoundError:
        return ""
    return "".join(line + "\n" for line in lines[-n:])


def export_derived(run_dir: Path, derived: Path) -> None:
    """Builder-visible copy: the report and run bookkeeping; never harness stdout (which
    carries the conversation) and never the proxy record."""
    if derived.exists():
        shutil.rmtree(derived)
    shutil.copytree(run_dir / "inventory", derived)
    for rel in ("meta/plan.json", "meta/run.json", "control/turns.json", "control/timeline.jsonl"):
        src = run_dir / rel
        if src.exists():
            shutil.copyfile(src, derived / src.name)
    ctl = run_dir / "control"
    for err in sorted(ctl.glob("*.stderr")):
        (derived / f"{err.stem}.stderr.tail").write_text(_tail(err))
    for ex in sorted(ctl.glob("turn*.exit")):
        shutil.copyfile(ex, derived / ex.name)


def run_inventory(
    harness: str,
    docker: Docker,
    api_key: str,
    agent_image: str,
    proxy_image: str,
    data: Path,
    stamp: str | None = None,
    cell: str | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    """Run one inventory session; return (raw run dir, derived dir, inventory)."""
    stamp = stamp or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    suffix = f"-{cell}" if cell else ""
    run_dir = data / "runs" / "pilot" / "inventory" / harness / f"{stamp}{suffix}"
    derived = DERIVED_DIR / f"{harness}{suffix}-{stamp}"
    plan = build_plan(harness, cell=cell)
    SCRATCH.mkdir(exist_ok=True)
    spec = plan.episode_spec(run_dir, SCRATCH, agent_image, proxy_image, sys.executable)
    (run_dir / "meta").mkdir(parents=True, exist_ok=True)
    (run_dir / "meta" / "plan.json").write_text(json.dumps(plan.manifest(), indent=2) + "\n")
    print(f"inventory: {harness} live-process run {stamp} ({plan.variant})", flush=True)
    runner = EpisodeRunner(spec, docker, api_key)
    interrupted: BaseException | None = None
    try:
        outcome = runner.execute()
    except KeyboardInterrupt as exc:  # teardown already ran; record what exists
        interrupted = exc
        outcome = runner.outcome
    try:
        (run_dir / "control" / "turns.json").write_text(
            json.dumps(outcome_json(outcome), indent=1) + "\n"
        )
        meta_path = run_dir / "meta" / "run.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        commit, dirty, commit_reason = code_commit()
        meta.update(
            {
                "code_commit": commit,
                "code_dirty": dirty,
                "code_commit_reason": commit_reason,
                "harness": harness,
                "cell": cell,
                "harness_version": plan.setup.harness_version,
                "invocation": "live_process",
                "live_runner_version": LIVE_RUNNER_VERSION,
                "started_utc": stamp,
                "settle_s": spec.settle_s,
            }
        )
        meta_path.write_text(json.dumps(meta, indent=1) + "\n")
        if interrupted is not None:
            raise interrupted
        inv = write_report(run_dir, run_dir / "inventory")
        export_derived(run_dir, derived)
    finally:
        give_back(run_dir, derived, DERIVED_DIR)
    return run_dir, derived, inv


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.inventory.live")
    parser.add_argument("--harness", required=True, choices=HARNESSES)
    parser.add_argument("--cell", default=None, choices=CELLS)
    parser.add_argument("--docker", default=os.environ.get("DOCKER", "docker"))
    parser.add_argument(
        "--agent-image", default=os.environ.get("AGENT_IMAGE", "nsr-study-agent:slice")
    )
    parser.add_argument(
        "--proxy-image", default=os.environ.get("PROXY_IMAGE", "nsr-study-proxy:slice")
    )
    args = parser.parse_args(argv)
    docker = Docker(args.docker)
    problems = preflight(docker, args.harness, args.agent_image, args.proxy_image, args.cell)
    if problems:
        for p in problems:
            print(f"inventory: preflight: {p}", file=sys.stderr)
        return 2
    api_key = os.environ.pop(KEY_ENV)
    run_dir, derived, inv = run_inventory(
        args.harness,
        docker,
        api_key,
        args.agent_image,
        args.proxy_image,
        data_root(),
        cell=args.cell,
    )
    del api_key
    print(summary_line(inv))
    print(f"inventory: raw run      {run_dir}")
    print(f"inventory: derived copy {derived}")
    turns = inv.get("turns") or []
    ok = inv.get("end_reason") == "completed" and all(t.get("ok") for t in turns)
    return 0 if ok else 1


def summary_line(inv: dict[str, Any]) -> str:
    neg = inv["negative_control"]
    verdict = "PASS" if neg["passed"] else "FINDING"
    sp = inv.get("system_prompt_stability") or {}
    ts = inv.get("tool_list_stability") or {}
    ab = inv.get("addendum_b_check") or {}
    as_sub = len(ab.get("main_loop_as_subagent") or [])
    as_main = len(ab.get("subagent_as_main_loop") or [])
    loaded = (inv.get("deferred_tools") or {}).get("loaded")
    return (
        f"inventory: end_reason {inv.get('end_reason')}; turns "
        f"{[(t.get('name'), t.get('ok')) for t in inv.get('turns') or []]}; "
        f"{len(inv['nsr_files'])} NSR files; exchanges {inv['role_counts']}; "
        f"main-loop system prompt byte-stable {sp.get('main_loop_byte_stable')}; "
        f"tool list byte-stable {ts.get('byte_stable')}; MCP tool loaded {loaded}; "
        f"addendum B misclassified (main->sub / sub->main) {as_sub}/{as_main}; "
        f"negative control {verdict} (informative {neg['informative']})"
    )


if __name__ == "__main__":
    sys.exit(main())
