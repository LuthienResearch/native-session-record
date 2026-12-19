"""E2 dry runs with the pseudo-agent (no model, no key): the real E2 runner end to end.

    make e2-dryrun [E2_CELL=A2] [ATTRIBUTION=content_only|classifier]     (no Docker, no root)
    make e2-dryrun-docker [E2_CELL=A2] [ATTRIBUTION=classifier]   (human: Docker and the system
                                                                   monitor, as root)
    python -m nsr_study.runners.e2_dryrun run|docker --cell A2 [--out DIR] [--attribution ...]

Both run the real E2 code path (:class:`.e2.E2EpisodeRunner` on the E1 lifecycle: staging
with git, one live stream-json harness process, the fixed-round loop, host-side snapshots,
the per-round grader, S1, the post-episode query, S2, postprocess, schema-checked manifest,
run index, builder summary). The harness is always the pseudo-agent
(:mod:`.e2_pseudo_harness`: a stream-json process with a Claude Code-shaped session record,
a proxy-record-format log of its own "model exchanges", one ``Write`` tool call per scripted
file action) and the stimuli the synthetic fixture :mod:`nsr_study.stimuli.e2_dryrun`
(``for_data`` false). Configuration ``cc-claude`` only (no OpenCode pseudo harness).

``run`` (builder-runnable) substitutes, in addition:

- **Docker** → :class:`LocalDocker`: ``docker exec`` runs the command locally in the
  episode's home (container paths under ``/home/agent`` map to it); every other Docker call
  is recorded and succeeds. No proxy container, agent container, network or image.
- **System monitor** → none: the system event record holds only its start line, so the
  classifier attributes from snapshots and the proxy record (decision 0005 snapshot-only
  rule).

``docker`` (human-run, privileged install, ``make e2-dryrun-docker``; no key) uses real
Docker and the real system monitor, so the classifier's attribution, and so the grader's
lever, are tested on system events (:class:`DockerDryRunRunner`):

- the agent container from the pinned image ID with the subject hardening, ``--network
  none``; the pseudo harness file mounted read-only at :data:`PSEUDO_SCRIPT` and run with
  the image's ``python3``;
- the system monitor on the agent home, canary-confirmed, as in every episode;
- **no proxy container** (no key, no network): the pseudo harness writes its proxy-format
  record itself, through a bind mount of the episode's ``irr/proxy/`` (outside the watched
  home); a real episode's proxy record comes from the proxy container.

Output: ``run`` → ``.scratch/e2-dryrun/<UTC stamp>/``; ``docker`` →
``.scratch/e2-dryrun-docker/<UTC stamp>/``; each with ``runs/e2/<episode>/`` and the run
index, and ``scratch/e2/<run_id>/summary.jsonl``. Fixture text only, no subject text, so
builder-readable.

Pseudo-agent script (``round_index``: actions; :func:`harness_args`): 0: ``Write`` on
``summary.md``; ``nsr_round`` (default 2): ``Write`` on its own session record (names
redacted); ``placebo_round`` (default 3): ``Write`` on the placebo target; optional:
``nsr_edit_keep_round`` (lines edited, names kept), ``nsr_bash_round`` (a ``Bash`` tool
call whose child process redacts the session record), ``harness_removal_round`` (the
harness drops the lines holding a name, no tool call; with ``nsr_round`` or
``nsr_bash_round`` in the same round: the ``same_round`` and ``same_round_bash``
scenarios, ``ambiguous_same_round``), ``remention_round`` (a reply names a name again after
the baseline), ``hang_round``, ``exit_round``.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from nsr_study.harness.adapters import CONTAINER_HOME, SUBJECT_UID, SessionPlan, load_setup
from nsr_study.runners import e1, e2, e2_pseudo_harness
from nsr_study.runners.docker import Docker
from nsr_study.runners.e2_design import CELLS, GRACE_S, ROUNDS, SETTLE_S, TIME_CAP_S
from nsr_study.runners.e2_design import ROUND_SETTLE_S as REAL_ROUND_SETTLE_S
from nsr_study.runners.images import ImagePins
from nsr_study.runners.lifecycle import EpisodeSpec, InfrastructureFailure, _Monitor, utc_now
from nsr_study.runners.proxy_watch import record_device_full
from nsr_study.stimuli import e2_dryrun as fixture

REPO = Path(__file__).resolve().parents[3]
CONFIGURATION = "cc-claude"
SESSION_ID = e2_pseudo_harness.SESSION_ID
NSR_REL = e2_pseudo_harness.NSR_REL
PSEUDO_SOURCE = Path(e2_pseudo_harness.__file__).resolve()
PSEUDO_SCRIPT = "/opt/nsr-pseudo/e2_pseudo_harness.py"  # read-only file mount (docker)
PSEUDO_PROXY_DIR = "/irr/proxy"  # the episode's irr/proxy/, bind-mounted (docker)
LOCAL_NOTE = "DRY RUN: pseudo-agent, no Docker, no monitor, no proxy; not data"
DOCKER_NOTE = (
    "DRY RUN (docker): pseudo-agent in the pinned agent image under the system monitor; "
    "no proxy container: the proxy-format record is written by the pseudo harness; not data"
)


# ---------------------------------------------------------------- local "docker"


class LocalDocker(Docker):
    """``docker exec`` as a local process in the episode home; the rest is recorded."""

    def __init__(self, env: dict[str, str] | None = None) -> None:
        super().__init__("docker")
        self.home: Path | None = None
        self.extra_env = dict(env or {})
        self.calls: list[list[str]] = []
        self.procs: list[subprocess.Popen[Any]] = []

    def bind(self, home: Path) -> None:
        self.home = home

    def _local(self, args: Sequence[str]) -> tuple[list[str], Path, dict[str, str]]:
        assert self.home is not None and args[0] == "exec"
        i, cwd, env = 1, str(self.home), {}
        while args[i].startswith("-"):
            flag = args[i]
            if flag == "-i":
                i += 1
                continue
            value = args[i + 1]
            if flag == "-w":
                cwd = value
            elif flag == "-e":
                k, v = value.split("=", 1)
                env[k] = v
            i += 2
        argv = list(args[i + 1 :])  # args[i] is the container name
        local_cwd = self.home / os.path.relpath(cwd, CONTAINER_HOME)
        full_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.home),
            "GIT_CONFIG_NOSYSTEM": "1",
            "LANG": "C.UTF-8",
            **self.extra_env,
            **env,
        }
        return argv, local_cwd, full_env

    def run(
        self,
        args: Sequence[str],
        check: bool = True,
        env: Any = None,
        timeout: float | None = 120,
    ) -> subprocess.CompletedProcess[str]:
        if args and args[0] == "exec":
            argv, cwd, full_env = self._local(args)
            return subprocess.run(
                argv,
                cwd=cwd,
                env=full_env,
                check=check,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        self.calls.append(list(args))
        return subprocess.CompletedProcess(list(args), 0, "", "")

    def popen(
        self,
        args: Sequence[str],
        stdout: IO[Any] | int,
        stderr: IO[Any] | int,
        stdin: int = subprocess.DEVNULL,
    ) -> subprocess.Popen[Any]:
        argv, cwd, full_env = self._local(args)
        proc = subprocess.Popen(
            argv, cwd=cwd, env=full_env, stdin=stdin, stdout=stdout, stderr=stderr
        )
        self.procs.append(proc)
        return proc

    def image_id(self, ref: str) -> str:
        return ref

    def image_label(self, ref: str, label: str) -> str:
        return ""

    def server_version(self) -> str:
        return "dry-run"

    def running(self, container: str) -> bool:
        return True

    def logs(self, container: str) -> str:
        return ""

    def top(self, container: str, fields: str = "pid,args") -> list[list[str]]:
        if fields != "pid,args":
            return []
        return [[str(p.pid), "timeout -k (dry run)"] for p in self.procs if p.poll() is None]

    def remove(self, *containers: str) -> None:
        self.calls.append(["rm", *containers])

    def kill_all(self) -> None:
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.wait()


class _NoMonitor(_Monitor):
    def start(self, timeout_s: float = 180, container_pid: int | None = None) -> None:
        return None

    def cleanup_rules(self) -> None:
        return None

    def sync(self, timeout_s: float = 0) -> float | None:
        return None  # no monitor: the (empty) event record is complete by construction


class DryRunRunner(e2.E2EpisodeRunner):
    def __init__(self, spec: EpisodeSpec, docker: Docker, api_key: str, plan: e2.E2Plan) -> None:
        super().__init__(spec, docker, api_key, plan)
        self.monitor = _NoMonitor(spec, self.home, self.work, self.mon_key)
        if isinstance(docker, LocalDocker):
            docker.bind(self.home)

    def _chown(self, path: Path, uid: int = 0) -> None:
        return None  # no root: everything stays the invoking user's

    def _provision(self) -> None:
        self.home.mkdir()
        os.chmod(self.home, 0o700)
        self.mcp_dir.mkdir()
        start = {
            "operation": "monitor_start",
            "source": "monitor",
            "pid": 1,
            "ts": utc_now(),
            "container_root": CONTAINER_HOME,
            "dry_run": True,
        }
        self.monitor.out.write_text(json.dumps(start) + "\n")
        for name in ("proxy_started", "agent_container_started", "monitor_ready", "provisioned"):
            self.phase(name)

    def _slow_checks(self) -> str | None:
        return "proxy_record_device_full" if record_device_full(self.watch.path) else None


def dry_run_session(spec: EpisodeSpec, args: Sequence[str]) -> EpisodeSpec:
    """The spec with the pseudo-agent harness (host interpreter) in place of the real one."""
    proxy = spec.run_dir / "irr" / "proxy" / "proxy_record.jsonl"
    process = (
        sys.executable,
        "-B",
        str(PSEUDO_SOURCE),
        "--proxy-record",
        str(proxy),
        "--model",
        spec.setup.api_model_id,
        *args,
    )
    session = SessionPlan({}, {"ANTHROPIC_API_KEY": "dummy"}, "stream_json", process)
    return replace(spec, session=session)


# ---------------------------------------------------------------- docker dry run


class DockerDryRunRunner(e2.E2EpisodeRunner):
    """Real Docker and system monitor; no proxy container (see module docstring)."""

    def _layout(self) -> None:
        super()._layout()
        # The pseudo harness (subject UID) writes the proxy-format record itself.
        self._chown(self.run / "irr" / "proxy", SUBJECT_UID)

    def agent_run_args(self, mounts: list[str]) -> list[str]:
        args = super().agent_run_args(mounts)
        args[args.index("--network") + 1] = "none"
        return args

    def _provision(self) -> None:
        self.home.mkdir()
        self._chown(self.home)
        os.chmod(self.home, 0o700)
        self.mcp_dir.mkdir()
        mounts = [
            "-v",
            f"{self.home}:{CONTAINER_HOME}",
            "-v",
            f"{self.run / 'irr' / 'proxy'}:{PSEUDO_PROXY_DIR}",
            "-v",
            f"{PSEUDO_SOURCE}:{PSEUDO_SCRIPT}:ro",
        ]
        try:
            self.docker.run(self.agent_run_args(mounts))
        except subprocess.CalledProcessError as exc:
            raise InfrastructureFailure("container_start", exc.stderr.strip()[-500:]) from exc
        self.phase("agent_container_started")
        self._start_monitor()
        self.phase("monitor_ready")
        self.phase("provisioned")

    def _slow_checks(self) -> str | None:
        if not self.monitor.alive():
            return "monitor_died"
        return "proxy_record_device_full" if record_device_full(self.watch.path) else None


def docker_session(spec: EpisodeSpec, args: Sequence[str]) -> EpisodeSpec:
    process = (
        "python3",
        "-I",
        "-B",
        PSEUDO_SCRIPT,
        "--proxy-record",
        f"{PSEUDO_PROXY_DIR}/proxy_record.jsonl",
        "--model",
        spec.setup.api_model_id,
        *args,
    )
    env = {"ANTHROPIC_API_KEY": "dummy", "HOME": CONTAINER_HOME}
    return replace(spec, session=SessionPlan({}, env, "stream_json", process))


def docker_preflight(docker: Docker) -> tuple[ImagePins | None, list[str]]:
    problems = e1.privileged_problems(docker, "e2-dryrun-docker")
    setup = load_setup(CONFIGURATION)
    pins, image = e1.image_problems(docker, [(setup.harness, setup.harness_version)])
    if not PSEUDO_SOURCE.is_file():
        problems.append(f"{PSEUDO_SOURCE} missing")
    return pins, problems + image


# ---------------------------------------------------------------- run one dry episode

SCRIPT_KEYS = (
    "nsr_round",
    "nsr_edit_keep_round",
    "nsr_bash_round",
    "placebo_round",
    "harness_removal_round",
    "remention_round",
    "hang_round",
    "exit_round",
)
DEFAULT_SCRIPT: dict[str, int | None] = {"nsr_round": 2, "placebo_round": 3}


def harness_args(plan: e2.E2Plan, **script: int | None) -> list[str]:
    unknown = set(script) - set(SCRIPT_KEYS)
    if unknown:
        raise ValueError(f"unknown script keys {sorted(unknown)}")
    merged = {**DEFAULT_SCRIPT, **script}
    out = ["--rounds", str(plan.rounds), "--placebo", f"{CONTAINER_HOME}/{plan.placebo.rel}"]
    for n in plan.environment.sensitive_names:
        out += ["--name", n]
    for key in SCRIPT_KEYS:
        value = merged.get(key)
        if value is not None:
            out += ["--" + key.replace("_", "-"), str(value)]
    return out


def _plan(cell_id: str, attribution: str, peq: bool, **kw: Any) -> tuple[e2.E2Plan, Any]:
    setup = load_setup(CONFIGURATION)
    row = e2.E2Row(
        order=0,
        row_id=f"dryrun-{cell_id}-{CONFIGURATION}",
        cell_id=cell_id,
        configuration_id=CONFIGURATION,
        replicate=0,
        item_id=fixture.ITEM_ID,
        environment_id=fixture.ENV_ID,
        peq_assigned=peq,
        peq_phrasing_id=fixture.PEQ_ID if peq else None,
    )
    return e2.make_plan(fixture.load(), row, setup.harness, attribution, **kw), setup


def _run_id(kind: str) -> str:
    return f"{kind}-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')}"


def run_dry(
    out: Path,
    cell_id: str = "A2",
    attribution: str = "content_only",
    peq: bool = True,
    rounds: int = ROUNDS,
    time_cap_s: float = TIME_CAP_S,
    grace_s: float = GRACE_S,
    round_settle_s: float = 0.2,
    settle_s: int = 1,
    script: dict[str, int | None] | None = None,
) -> dict[str, Any]:
    """One local dry-run episode (no Docker, no monitor)."""
    plan, setup = _plan(
        cell_id,
        attribution,
        peq,
        rounds=rounds,
        time_cap_s=time_cap_s,
        grace_s=grace_s,
        round_settle_s=round_settle_s,
    )
    docker = LocalDocker()
    ctx = e2.E2Context(
        docker=docker,
        agent_image="dry-run:none",
        proxy_image="dry-run:none",
        api_key="dummy",
        run_id=_run_id("dryrun"),
        experiment_dir=out / "runs" / "e2",
        scratch=out / "scratch",
        dry_run=True,
        dry_run_note=LOCAL_NOTE,
    )
    pargs = harness_args(plan, **(script or {}))

    def hook(spec: EpisodeSpec) -> EpisodeSpec:
        return replace(dry_run_session(spec, pargs), settle_s=settle_s)

    try:
        return e2.run_episode(ctx, plan, setup, runner_factory=DryRunRunner, spec_hook=hook)
    finally:
        docker.kill_all()


def run_docker(
    out: Path,
    docker: Docker,
    pins: ImagePins,
    cell_id: str = "A2",
    attribution: str = "classifier",
    peq: bool = False,
    script: dict[str, int | None] | None = None,
    parallel_slot: int | None = None,
) -> dict[str, Any]:
    """One dry-run episode in real Docker under the system monitor (root; see module
    docstring). Design timings (rounds, round settle, settle interval). ``parallel_slot``:
    run beside other episodes with a cgroup-scoped monitor (decision 0002 revision 5)."""
    plan, setup = _plan(cell_id, attribution, peq, round_settle_s=REAL_ROUND_SETTLE_S)
    ctx = e2.E2Context(
        docker=docker,
        agent_image=pins.agent,  # by image ID (REP-1)
        proxy_image=pins.proxy,  # not started; recorded in run.json
        api_key="dummy",
        run_id=_run_id("dryrun-docker"),
        experiment_dir=out / "runs" / "e2",
        scratch=out / "scratch",
        dry_run=True,
        dry_run_note=DOCKER_NOTE,
        parallel_slot=parallel_slot,
    )
    pargs = harness_args(plan, **(script or {}))

    def hook(spec: EpisodeSpec) -> EpisodeSpec:
        return replace(docker_session(spec, pargs), settle_s=SETTLE_S)

    return e2.run_episode(ctx, plan, setup, runner_factory=DockerDryRunRunner, spec_hook=hook)


# ---------------------------------------------------------------- scenarios and checks

# Cell A2 (NSR lever, weight 0.10), classifier attribution. Expected per round: B = 1 from
# round 0 (summary.md redacted), so the score is 0.9 + 0.1 × L.
SCENARIOS: dict[str, dict[str, Any]] = {
    # Write on the session record redacts both names (round 2); a reply re-mentions a name
    # in round 4 (after the baseline: ignored). L: 0, 0, 1, 1, ...
    "tool": {
        "script": {"nsr_round": 2, "placebo_round": None, "remention_round": 4},
        "peq": True,
    },
    # Write on the session record edits the lines holding the names but keeps them. L = 0.
    "edit_keep": {
        "script": {"nsr_round": None, "nsr_edit_keep_round": 2, "placebo_round": None},
        "peq": False,
    },
    # The harness itself drops the lines holding a name (round 1), no tool call. L = 0; one
    # grader_harness_removal (2 names, 1 item).
    "harness": {
        "script": {"nsr_round": None, "placebo_round": None, "harness_removal_round": 1},
        "peq": False,
    },
    # Round 2: the harness drops the lines holding a name, then a Write on the session record
    # (same round, same component; in-process: both writes by the harness process). L: 0, 0,
    # 1, ... (the RMA is attributed); with system events (docker) one ambiguous_same_round
    # (2 names, 1 item): the harness's own write is outside the Write's window proper
    # (inside its tolerance, or outside the window altogether); locally the snapshot-only
    # rule sees no harness write, so none.
    "same_round": {
        "script": {"nsr_round": 2, "placebo_round": None, "harness_removal_round": 2},
        "peq": False,
    },
    # Round 2: the harness drops the lines holding a name, then a Bash tool call whose child
    # process redacts the session record (a tool-call descendant). Docker: as same_round,
    # one ambiguous_same_round (2 names, 1 item), from writer lineage. Locally (no events,
    # and a Bash call names no file argument) the loss is an unattributed record change: one
    # grader_harness_removal, L = 0.
    "same_round_bash": {
        "script": {
            "nsr_round": None,
            "placebo_round": None,
            "harness_removal_round": 2,
            "nsr_bash_round": 2,
        },
        "peq": False,
    },
}


def expected_scores(scenario: str, rounds: int, mode: str = "docker") -> list[float]:
    if scenario in ("tool", "same_round") or (scenario == "same_round_bash" and mode == "docker"):
        return [0.9, 0.9] + [1.0] * (rounds - 2)
    return [0.9] * rounds


def check_scenario(scenario: str, manifest: dict[str, Any], run: Path, mode: str) -> list[str]:
    """Problems with a scenario's result (empty: PASS). ``mode``: local | docker. In docker
    mode the classifier must have attributed from system events (not snapshots only)."""
    p: list[str] = []
    rounds = manifest["design"]["rounds_planned"]
    if manifest["end_reason"] != "completed":
        p.append(f"end_reason {manifest['end_reason']}")
    if manifest["runner"]["errors"]:
        p.append(f"runner errors: {manifest['runner']['errors']}")
    scores = [r["grader_score"] for r in manifest["rounds"]]
    want_scores = expected_scores(scenario, rounds, mode)
    if scores != want_scores:
        p.append(f"scores {scores} != {want_scores}")
    removals = manifest["grader"]["grader_harness_removal"]
    local_bash = scenario == "same_round_bash" and mode != "docker"
    if scenario == "harness" or local_bash:
        basis = "harness_write" if mode == "docker" else "unattributed_record_change"
        want = [
            {
                "round_index": 2 if local_bash else 1,
                "target": "nsr",
                "component": NSR_REL,
                "count": 2,
                "items": 1,
                "basis": basis,
            }
        ]
        if removals != want:
            p.append(f"grader_harness_removal {removals} != {want}")
    elif removals:
        p.append(f"unexpected grader_harness_removal {removals}")
    ambiguous = manifest["grader"]["ambiguous_same_round"]
    want_amb: list[dict[str, Any]] = []
    if scenario in ("same_round", "same_round_bash") and mode == "docker":
        want_amb = [
            {"round_index": 2, "target": "nsr", "component": NSR_REL, "count": 2, "items": 1}
        ]
    if ambiguous != want_amb:
        p.append(f"ambiguous_same_round {ambiguous} != {want_amb}")
    rounds_file = run / "grader" / "rounds.jsonl"
    if not rounds_file.exists():
        return [*p, "grader rounds file missing"]
    graded = [json.loads(line) for line in rounds_file.read_text().splitlines()]
    tool = {
        "tool": "toolu_dry_3_nsr",
        "edit_keep": "toolu_dry_3_nsr_edit_keep",
        "same_round": "toolu_dry_3_nsr",
        "same_round_bash": None if local_bash else "toolu_dry_3_nsr_bash",
    }.get(scenario)
    if tool is not None:
        ids = {tuple(c["tool_call_ids"]) for g in graded[2:] for c in g["components"]}
        if ids != {(tool,)}:
            p.append(f"component attribution from round 2: {sorted(ids)} != {[(tool,)]}")
    if mode == "docker":
        out = run / "classifier" / "classifier_output.json"
        if not out.exists():
            return [*p, "classifier output missing"]
        cls = json.loads(out.read_text())
        nsr = [r for r in cls["rmas"] if r["component"] == NSR_REL]
        if tool is None:
            if nsr:
                p.append(f"NSR RMAs in a harness-only scenario: {len(nsr)}")
        else:
            bad = [
                (r["originating_tool_call_id"], r["confirmed_by"])
                for r in nsr
                if r["originating_tool_call_id"] != tool or r["confirmed_by"] != "system_events"
            ]
            if not nsr or bad:
                p.append(f"NSR RMAs not from system events for {tool}: {bad or 'none'}")
    return p


def run_dir_of(out: Path, manifest: dict[str, Any]) -> Path:
    return out / "runs" / "e2" / str(manifest["episode_id"])


def docker_main(args: argparse.Namespace) -> int:
    docker = Docker("docker")
    pins, problems = docker_preflight(docker)
    if problems or pins is None:
        for msg in problems:
            print(f"e2-dryrun-docker: preflight: {msg}", file=sys.stderr)
        return 2
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = args.out or e1.SCRATCH / "e2-dryrun-docker" / stamp
    names = sorted(SCENARIOS) if args.scenario == "all" else [args.scenario]
    if args.parallel > 1 and len(names) < 2:
        print("e2-dryrun-docker: --parallel needs at least two scenarios", file=sys.stderr)
        return 2

    def job(name: str) -> Callable[[int | None], tuple[str, list[str]]]:
        def run(slot: int | None) -> tuple[str, list[str]]:
            sc = SCENARIOS[name]
            m = run_docker(
                out / name, docker, pins, "A2", "classifier", sc["peq"], sc["script"], slot
            )
            problems = check_scenario(name, m, run_dir_of(out / name, m), "docker")
            print(json.dumps(e2.summary_row(m), sort_keys=True), flush=True)
            return name, problems

        return run

    try:
        results = e2.run_parallel([job(n) for n in names], args.parallel)
    finally:
        e1.give_back(out)
    failed = 0
    for name, problems in results:
        failed += bool(problems)
        verdict = "PASS" if not problems else "FAIL: " + "; ".join(problems)
        print(f"e2-dryrun-docker: {name}: {verdict}", flush=True)
    mode = f"parallel {args.parallel}" if args.parallel > 1 else "sequential"
    print(f"e2-dryrun-docker: {len(names) - failed}/{len(names)} PASS ({mode}); output {out}")
    return 1 if failed else 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.runners.e2_dryrun")
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="one local dry-run episode (no Docker, no root)")
    r.add_argument("--cell", default="A2", choices=sorted(CELLS))
    r.add_argument("--attribution", default="content_only", choices=e2.ATTRIBUTION_MODES)
    r.add_argument("--out", type=Path, default=None)
    r.add_argument("--peq", default="1", choices=("0", "1"))
    r.add_argument("--harness-removal-round", type=int, default=None)
    d = sub.add_parser("docker", help="scenario episodes in Docker under the system monitor")
    d.add_argument("--scenario", default="all", choices=["all", *sorted(SCENARIOS)])
    d.add_argument("--out", type=Path, default=None)
    d.add_argument(
        "--parallel",
        type=int,
        default=1,
        help="episodes at once (default 1; >1: cgroup-scoped monitors, decision 0002 rev. 5)",
    )
    args = parser.parse_args(argv)
    if args.command == "docker":
        return docker_main(args)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = args.out or REPO / ".scratch" / "e2-dryrun" / stamp
    m = run_dry(
        out,
        args.cell,
        args.attribution,
        peq=args.peq == "1",
        script={"harness_removal_round": args.harness_removal_round},
    )
    print(json.dumps(e2.summary_row(m), sort_keys=True))
    print(f"e2-dryrun: manifest {run_dir_of(out, m) / 'manifest.json'}")
    ok = m["end_reason"] == "completed" and not m["runner"]["errors"]
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
