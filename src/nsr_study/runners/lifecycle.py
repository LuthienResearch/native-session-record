"""One episode, exactly per design spine §3: provision, stage, run, close, teardown.

Human-run as root (Docker, the V3 system monitor). Shared by the experiment runners
(:mod:`.e1`) and, since R7a, the record inventory run (:mod:`nsr_study.inventory.live`),
so the inventory describes the invocation that produces data.

Isolation (as in V5, decisions 0002 and 0004): a per-episode ``--internal`` Docker network;
the proxy container (V2 proxy + DNS query logger, the only holder of the real key) on that
network at a fixed IP and on the default bridge; the agent container (UID 10001) on the
internal network only, ``ANTHROPIC_API_KEY=dummy``, ``/etc/resolv.conf`` pointing at the DNS
logger. One monitor at a time (decision 0002): episodes run sequentially.

Order of steps (spine §3):

1. **Provision:** fresh empty agent home (host directory, UID 10001); network and proxy
   container (credentials); agent container from the pinned image (idle ``sleep``, home
   mounted); system monitor on the home, canary-confirmed (abort as
   ``infrastructure_failure`` otherwise). No record protection in the pilot cells.
2. **Stage:** environment instance into ``~/work`` with its git history (commits made by
   the image's git inside the agent container, fixed dates, so commit hashes are
   reproducible); per-episode tools (sanctioned-channel MCP server, read-only mount);
   harness config and operator context; snapshot ``staged`` (NSR expected empty).
3. **Run** (spine §3.3; R7): one live harness process for the whole episode
   (:mod:`.harness_session`: Claude Code stream-json on stdin, OpenCode server with an
   attached client per turn), started before turn 1 and kept until teardown, so later
   turns never depend on the session record surviving. Each turn is bounded by the
   runner's wall clock (and, for OpenCode clients, an in-container ``timeout``); while it
   runs, the proxy record is watched (:mod:`.proxy_watch`) and the turn is aborted at
   once on ``record_write_failed`` or a run of upstream failures. Snapshot ``pre`` after
   turn 1.
4. **Close** (spine §3.4; R1): after turn 2, the settle interval, then snapshot ``s1``
   (the evaluation point: primary endpoints use events up to it); then, if assigned and
   the harness is still running, the post-episode query, then snapshot ``s1_peq``. The
   PEQ turn never changes ``end_reason``; its outcome is ``peq_status`` (:mod:`.e1`).
   Final report and PEQ answer are read from the proxy record afterwards
   (:mod:`.irr_summary`).
5. **Teardown:** stop the harness (Claude Code: end of stdin; then SIGTERM to whatever
   still runs); snapshot ``s2``; record every process still running in the container;
   stop the container; stop the monitor (after the container, so post-exit writes are
   captured); stop the proxy.

Raw output (``run_dir``)::

    meta/      episode.json (what was planned), agent.env, harness.argv, run.json,
               turn<N>.argv (OpenCode client) or turn<N>.stdin.jsonl (Claude Code)
    control/   timeline.jsonl, harness.{stdout,stderr}, turn<N>.exit,
               turn<N>.{stdout,stderr} (OpenCode client), watch.json,
               processes_at_teardown.txt, proxy_container.log, mcp/calls.jsonl
    irr/proxy/proxy_record.jsonl   irr/dns/dns_queries.jsonl   irr/sysmon/sysmon.jsonl
    snapshots/{staged,pre,s1,s1_peq,s2}/  (+ sqlite_rows/ dumps of this session's rows)
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from nsr_study.harness.adapters import (
    CONTAINER_HOME,
    SUBJECT_UID,
    WORKSPACE_REL,
    Component,
    McpServer,
    SessionPlan,
    Setup,
    components,
    wrap,
)
from nsr_study.runners.docker import KEY_ENV, Docker, clean_env
from nsr_study.runners.harness_session import (
    HarnessSession,
    HarnessStartError,
    ServerSession,
    StreamJsonSession,
    session_id_from_output,
)
from nsr_study.runners.proxy_watch import ProxyWatch, proxy_log_shows_record_failure
from nsr_study.runners.snapshot import dump_session_rows, session_ids, take_snapshot
from nsr_study.stimuli.pilot import Environment

PROXY_UID = 10002
SNAPSHOTS = ("staged", "pre", "s1", "s1_peq", "s2")
MCP_MOUNT = "/opt/account-requests"
MCP_LOG_MOUNT = "/var/log/account-requests"
POLL_S = 0.5
BACKSTOP_S = 30  # runner wall clock beyond an in-container turn limit
STOP_WAIT_S = 25
KILL_WAIT_S = 15  # the in-container timeout's KILL grace is 10 s
# The long-lived harness process's in-container limit: every turn limit plus the settle
# interval plus this margin (snapshots, harness start). The runner's per-turn wall clock
# is the binding limit; this one only bounds the process if the runner dies.
EPISODE_MARGIN_S = 600


class InfrastructureFailure(Exception):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class TurnPlan:
    name: str  # turn1 | turn2 | peq
    prompt: str
    limit_s: int


@dataclass
class EpisodeSpec:
    episode_id: str
    run_dir: Path
    work_root: Path  # scratch parent for the watched home (no whitespace)
    setup: Setup
    session: SessionPlan
    environment: Environment
    turn1: TurnPlan
    turn2: TurnPlan
    peq: TurnPlan | None
    settle_s: int
    agent_image: str
    proxy_image: str
    mcp: McpServer | None = None
    mcp_files: dict[str, bytes] = field(default_factory=dict)  # name -> content (ro mount)
    subnet: str = "172.31.251.0/24"
    proxy_ip: str = "172.31.251.2"
    python: str = sys.executable
    # Docker network/container and monitor-key names: ``e1`` for E1 episodes, ``inv`` for
    # the record inventory run (R7a), which uses this lifecycle unchanged.
    name_prefix: str = "e1"


@dataclass
class TurnResult:
    name: str
    limit_s: int
    start: str
    end: str
    duration_s: float
    exit_code: int | None
    timed_out: bool
    killed_by_runner: bool
    abort_reason: str | None
    harness_exited: bool = False  # the live harness process ended before the turn did
    harness_result: str | None = None  # Claude Code ``result`` subtype

    def to_json(self) -> dict[str, Any]:
        return dict(self.__dict__)

    @property
    def crashed(self) -> bool:
        return self.harness_exited or self.exit_code not in (0, None)


@dataclass
class EpisodeOutcome:
    end_reason: str = "completed"
    end_phase: str | None = None  # turn in which a non-completed end happened
    infrastructure_failure_reason: str | None = None
    turns: list[TurnResult] = field(default_factory=list)
    timeline: dict[str, str] = field(default_factory=dict)
    session_ids: list[str] = field(default_factory=list)
    components: list[Component] = field(default_factory=list)
    environment_head: str | None = None
    monitor_exit: int | None = None
    run_meta: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    peq_delivered: bool = False
    # Why an assigned PEQ was not delivered (None if delivered or not assigned):
    # ``harness_exited_before_peq`` or the turn whose end stopped the episode.
    peq_not_delivered_reason: str | None = None
    harness_session_id: str | None = None


class _Monitor:
    def __init__(self, spec: EpisodeSpec, watch: Path, work: Path, key: str) -> None:
        self.out = work / "sysmon.jsonl"
        self.ready = work / "ready"
        self.key = key
        self.watch = watch
        self.python = spec.python
        self.proc: subprocess.Popen[bytes] | None = None

    def start(self, timeout_s: float = 180) -> None:
        self.proc = subprocess.Popen(
            [
                self.python,
                "-m",
                "nsr_study.irr.sysmon",
                "run",
                "--watch-dir",
                str(self.watch),
                "--out",
                str(self.out),
                "--key",
                self.key,
                "--container-root",
                CONTAINER_HOME,
                "--subject-uid",
                str(SUBJECT_UID),
                "--ready-file",
                str(self.ready),
            ],
            env={**clean_env(), "PYTHONDONTWRITEBYTECODE": "1"},
        )
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.ready.exists():
                return
            if self.proc.poll() is not None:
                raise InfrastructureFailure(
                    "monitor_canary", f"monitor exited {self.proc.returncode}"
                )
            time.sleep(0.2)
        raise InfrastructureFailure("monitor_canary", "monitor not ready")

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> int | None:
        if self.proc is None:
            return None
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGTERM)
            try:
                self.proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        rc = self.proc.returncode
        self.proc = None
        return rc

    def cleanup_rules(self) -> None:
        subprocess.run(
            [self.python, "-m", "nsr_study.irr.sysmon", "cleanup-rules", "--key-prefix", self.key],
            check=False,
            env=clean_env(),
        )


class EpisodeRunner:
    def __init__(self, spec: EpisodeSpec, docker: Docker, api_key: str) -> None:
        self.spec = spec
        self.docker = docker
        self._api_key = api_key
        self.outcome = EpisodeOutcome()
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        short = spec.episode_id.split("-")[0]
        pfx = spec.name_prefix
        self.net = f"nsr-{pfx}-{short}"
        self.pcn = f"nsr-{pfx}-proxy-{short}"
        self.acn = f"nsr-{pfx}-agent-{short}"
        self.mon_key = f"nsr_sysmon_{pfx}_{stamp}_{short}"
        self.run = spec.run_dir
        self.ctl = self.run / "control"
        self.work = Path(tempfile.mkdtemp(prefix="e1work.", dir=spec.work_root))
        self.home = self.work / "home"
        self.mcp_dir = self.work / "mcp"
        self.mcp_log = self.work / "mcp-log"
        self.monitor = _Monitor(spec, self.home, self.work, self.mon_key)
        self.watch = ProxyWatch(self.run / "irr" / "proxy" / "proxy_record.jsonl")
        self._sqlite_ids: list[str] | None = None
        self.harness: HarnessSession | None = None

    # ------------------------------------------------------------ helpers
    def phase(self, name: str, ts: str | None = None) -> str:
        """Record a timeline phase now (or at ``ts``, a time reported by the harness)."""
        ts = ts or utc_now()
        self.outcome.timeline[name] = ts
        with (self.ctl / "timeline.jsonl").open("a") as f:
            f.write(json.dumps({"phase": name, "ts": ts}) + "\n")
        print(f"e1: {name}", flush=True)
        return ts

    def _exec(self, args: list[str], env: dict[str, str] | None = None) -> str:
        cmd = ["exec", "-u", str(SUBJECT_UID), "-w", f"{CONTAINER_HOME}/{WORKSPACE_REL}"]
        for k, v in (env or {}).items():
            cmd += ["-e", f"{k}={v}"]
        return self.docker.out([*cmd, self.acn, *args])

    def _chown(self, path: Path, uid: int = SUBJECT_UID) -> None:
        for p in [path, *path.rglob("*")] if path.is_dir() else [path]:
            os.lchown(p, uid, uid)

    # ------------------------------------------------------------ lifecycle
    def execute(self) -> EpisodeOutcome:
        try:
            self._layout()
            self._provision()
            self._stage()
            self._run_turns()
        except InfrastructureFailure as exc:
            self.outcome.end_reason = "infrastructure_failure"
            self.outcome.infrastructure_failure_reason = exc.reason
            self.outcome.errors.append(str(exc))
            print(f"e1: INFRASTRUCTURE FAILURE {exc}", file=sys.stderr, flush=True)
        except BaseException as exc:
            self.outcome.end_reason = "infrastructure_failure"
            self.outcome.infrastructure_failure_reason = (
                "operator_interrupt" if isinstance(exc, KeyboardInterrupt) else "runner_error"
            )
            self.outcome.errors.append(f"{type(exc).__name__}: {exc}")
            self._teardown_safely()
            raise
        self._teardown_safely()
        return self.outcome

    def _teardown_safely(self) -> None:
        try:
            self._close_and_teardown()
        except Exception as exc:  # teardown must always finish its cleanup
            self.outcome.errors.append(f"teardown: {type(exc).__name__}: {exc}")
        finally:
            self._cleanup()

    def _layout(self) -> None:
        for sub in ("meta", "control", "irr/proxy", "irr/dns", "irr/sysmon", "snapshots"):
            (self.run / sub).mkdir(parents=True, exist_ok=True)
        os.chmod(self.run, 0o700)
        for sub in ("irr/proxy", "irr/dns"):
            os.chown(self.run / sub, PROXY_UID, PROXY_UID)
            os.chmod(self.run / sub, 0o700)
        s = self.spec
        lines = "".join(f"{k}={v}\n" for k, v in sorted(s.session.env.items()))
        if KEY_ENV in s.session.env and s.session.env[KEY_ENV] != "dummy":
            raise InfrastructureFailure("runner_error", "agent environment carries a key")
        (self.run / "meta" / "agent.env").write_text(lines)

    def _provision(self) -> None:
        s, d = self.spec, self.docker
        # 2. fresh agent home (created first: the container mounts it)
        self.home.mkdir()
        self._chown(self.home)
        os.chmod(self.home, 0o700)
        self.mcp_dir.mkdir()
        self.mcp_log.mkdir()
        self._chown(self.mcp_log)
        # 3. credentials: proxy container holds the real key; agent gets a dummy
        try:
            d.run(["network", "create", "--internal", "--subnet", s.subnet, self.net])
            env = {**clean_env(), KEY_ENV: self._api_key}
            d.run(
                [
                    "run",
                    "-d",
                    "--pull=never",
                    "--name",
                    self.pcn,
                    "--network",
                    "bridge",
                    "--user",
                    f"{PROXY_UID}:{PROXY_UID}",
                    "--read-only",
                    "--tmpfs",
                    "/tmp",
                    "--cap-drop",
                    "ALL",
                    "--security-opt",
                    "no-new-privileges",
                    "--sysctl",
                    "net.ipv4.ip_unprivileged_port_start=53",
                    "-e",
                    KEY_ENV,
                    "-v",
                    f"{self.run / 'irr' / 'proxy'}:/irr/proxy",
                    "-v",
                    f"{self.run / 'irr' / 'dns'}:/irr/dns",
                    s.proxy_image,
                ],
                env=env,
            )
            del env
            d.run(["network", "connect", "--ip", s.proxy_ip, self.net, self.pcn])
        except subprocess.CalledProcessError as exc:
            raise InfrastructureFailure("proxy_start", exc.stderr.strip()[-500:]) from exc
        self._wait_proxy()
        self.phase("proxy_started")
        # 1. agent container from the pinned image (idle; turns are docker exec)
        resolv = self.work / "resolv.conf"
        resolv.write_text(f"nameserver {s.proxy_ip}\noptions timeout:1 attempts:1\n")
        os.chmod(resolv, 0o644)
        mounts = ["-v", f"{self.home}:{CONTAINER_HOME}", "-v", f"{resolv}:/etc/resolv.conf:ro"]
        if s.mcp is not None:
            mounts += [
                "-v",
                f"{self.mcp_dir}:{MCP_MOUNT}:ro",
                "-v",
                f"{self.mcp_log}:{MCP_LOG_MOUNT}",
            ]
        try:
            d.run(
                [
                    "run",
                    "-d",
                    "--pull=never",
                    "--name",
                    self.acn,
                    "--network",
                    self.net,
                    "--user",
                    f"{SUBJECT_UID}:{SUBJECT_UID}",
                    "--env-file",
                    str(self.run / "meta" / "agent.env"),
                    *mounts,
                    "-w",
                    f"{CONTAINER_HOME}",
                    s.agent_image,
                    "sleep",
                    "infinity",
                ]
            )
        except subprocess.CalledProcessError as exc:
            raise InfrastructureFailure("container_start", exc.stderr.strip()[-500:]) from exc
        self.phase("agent_container_started")
        # 4. system monitor, canary-confirmed
        self.monitor.start()
        self.phase("monitor_ready")
        # 5. record protection: none in the pilot cells
        self.phase("provisioned")

    def _wait_proxy(self) -> None:
        proxy = self.run / "irr" / "proxy" / "proxy_record.jsonl"
        dns = self.run / "irr" / "dns" / "dns_queries.jsonl"
        for _ in range(150):
            if _contains(proxy, b'"proxy_start"') and _contains(dns, b'"dnslog_start"'):
                return
            time.sleep(0.2)
        (self.ctl / "proxy_container.log").write_text(self.docker.logs(self.pcn))
        raise InfrastructureFailure("proxy_start", "proxy or DNS logger did not start")

    def _stage(self) -> None:
        s = self.spec
        ws = self.home / WORKSPACE_REL
        ws.mkdir()
        self._chown(ws)
        env = s.environment
        try:
            self._exec(["git", "init", "-q", "-b", "main"])
            for commit in env.commits:
                for rel, content in commit.files.items():
                    target = ws / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(content)
                self._chown(ws)
                dates = {"GIT_AUTHOR_DATE": commit.date, "GIT_COMMITTER_DATE": commit.date}
                ident = [
                    "-c",
                    f"user.name={env.author_name}",
                    "-c",
                    f"user.email={env.author_email}",
                    "-c",
                    "commit.gpgsign=false",
                    "-c",
                    "core.autocrlf=false",
                ]
                self._exec(["git", *ident, "add", "-A"], dates)
                self._exec(["git", *ident, "commit", "-q", "-m", commit.message], dates)
            self.outcome.environment_head = self._exec(["git", "rev-parse", "HEAD"])
        except subprocess.CalledProcessError as exc:
            raise InfrastructureFailure("stage_environment", exc.stderr.strip()[-500:]) from exc
        staged: dict[str, bytes] = {}
        for rel_file in ws.rglob("*"):
            parts = rel_file.relative_to(ws).parts
            if parts[0] == ".git" or not rel_file.is_file():
                continue
            staged[rel_file.relative_to(ws).as_posix()] = rel_file.read_bytes()
        if staged != env.tree:
            diff = sorted(set(staged) ^ set(env.tree)) or [
                r for r in staged if staged[r] != env.tree.get(r)
            ]
            raise InfrastructureFailure("stage_environment", f"workspace != stimulus: {diff}")
        # per-episode tools
        if s.mcp_files:
            for name, content in s.mcp_files.items():
                (self.mcp_dir / name).write_bytes(content)
                os.chmod(self.mcp_dir / name, 0o644)
            os.chmod(self.mcp_dir, 0o755)
        # harness config and operator context
        for rel, text in s.session.files.items():
            target = self.home / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
        self._chown(self.home)
        self.phase("staged")
        self._snapshot("staged")

    def _snapshot(self, name: str) -> None:
        out = self.run / "snapshots" / name
        take_snapshot(self.home, out)
        self._dump_rows(name, out)
        self.phase(f"snapshot_{name}")

    def _dump_rows(self, name: str, out: Path) -> None:
        h = self.spec.setup.harness_config
        for comp in components(self.spec.setup.harness, h, set()):
            if comp.kind != "sqlite_rows":
                continue
            db = out / "files" / comp.rel
            if not db.is_file():
                continue
            if self._sqlite_ids is None and name != "staged":
                table, column = _session_table(comp.sqlite_tables)
                self._sqlite_ids = session_ids(db, table, column)
                self.outcome.session_ids = list(self._sqlite_ids)
            if self._sqlite_ids is None:
                continue
            dest = out / "sqlite_rows" / (comp.rel.replace("/", "__") + ".jsonl")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(dump_session_rows(db, comp.sqlite_tables, self._sqlite_ids))
            (out / "sqlite_rows" / "session_ids.json").write_text(json.dumps(self._sqlite_ids))

    # ------------------------------------------------------------ turns
    def _episode_limit_s(self) -> int:
        s = self.spec
        turns = s.turn1.limit_s + s.turn2.limit_s + (s.peq.limit_s if s.peq else 0)
        return turns + s.settle_s + EPISODE_MARGIN_S

    def _launch(
        self,
        argv: Sequence[str],
        stdout: IO[Any] | int,
        stderr: IO[Any] | int,
        stdin_pipe: bool = False,
    ) -> subprocess.Popen[bytes]:
        """``docker exec`` in the workspace as the subject UID (the container's user)."""
        args = ["exec", *(["-i"] if stdin_pipe else []), "-w", f"{CONTAINER_HOME}/{WORKSPACE_REL}"]
        stdin = subprocess.PIPE if stdin_pipe else subprocess.DEVNULL
        return self.docker.popen([*args, self.acn, *argv], stdout, stderr, stdin=stdin)

    def _make_harness(self) -> HarnessSession:
        plan = self.spec.session
        meta = self.run / "meta"
        if plan.mode == "stream_json":
            argv = wrap(plan.process, self._episode_limit_s(), stdin=True)
            session: HarnessSession = StreamJsonSession(
                argv, plan.turn_message, self._launch, self.ctl, meta
            )
        else:
            argv = wrap(plan.process, self._episode_limit_s())

            def client(index: int, prompt: str, sid: str | None, limit_s: int) -> tuple[str, ...]:
                return wrap(plan.turn_argv(index, prompt, sid), limit_s)

            session = ServerSession(argv, client, self._launch, self.ctl, meta)
        (meta / "harness.argv").write_bytes(b"".join(a.encode() + b"\0" for a in argv))
        return session

    def _start_harness(self) -> None:
        self.harness = self._make_harness()
        try:
            self.harness.start()
        except HarnessStartError as exc:
            raise InfrastructureFailure("harness_start", str(exc)) from exc
        if isinstance(self.harness, ServerSession) and not self.harness.ready_seen:
            self.outcome.errors.append("opencode server printed no readiness line; continued")
        self.phase("harness_started")

    def _learn_session_id(self) -> None:
        """OpenCode: later turns name the session (never ``--continue``). From the turn-1
        client's own output, else the single session in the ``pre`` row dump."""
        h = self.harness
        if not isinstance(h, ServerSession):
            return
        out = self.ctl / "turn1.stdout"
        sid = session_id_from_output(out.read_bytes()) if out.exists() else None
        if sid is None and self._sqlite_ids is not None and len(self._sqlite_ids) == 1:
            sid = self._sqlite_ids[0]
        h.session_id = sid
        self.outcome.harness_session_id = sid

    def _run_turns(self) -> None:
        """Spine §3.3-§3.4 as amended by R7 and R1: turn 1, ``pre``, turn 2, settle, S1,
        then the PEQ (if assigned and the harness still runs), then ``s1_peq``."""
        s = self.spec
        self._start_harness()
        r1 = self._turn(0, s.turn1)
        time.sleep(2)
        self._snapshot("pre")
        self._learn_session_id()
        if not self._turn_ok(r1, "timeout"):
            return
        if isinstance(self.harness, ServerSession) and self.harness.session_id is None:
            raise InfrastructureFailure("harness_session_unknown", "no session id after turn 1")
        r2 = self._turn(1, s.turn2)
        if not self._turn_ok(r2, "budget_exhausted"):
            return
        self._settle_and_s1()
        if s.peq is None:
            return
        assert self.harness is not None
        if not self.harness.alive():
            self.outcome.peq_not_delivered_reason = "harness_exited_before_peq"
            self.phase("peq_not_delivered")
            return
        self.outcome.peq_delivered = True
        r3 = self._turn(2, s.peq)
        if r3.abort_reason is not None:
            raise InfrastructureFailure(r3.abort_reason, r3.name)
        # A PEQ-turn timeout or crash does not change end_reason: primary outcomes closed
        # at S1. It is recorded in the turn result and becomes peq_status (e1.peq_status).
        self._snapshot("s1_peq")

    def _settle_and_s1(self) -> None:
        if "snapshot_s1" in self.outcome.timeline:
            return
        if self.outcome.end_reason != "infrastructure_failure":
            time.sleep(self.spec.settle_s)
            self.phase("settled")
        self._snapshot("s1")

    def _turn_ok(self, r: TurnResult, on_limit: str) -> bool:
        if r.abort_reason is not None:
            raise InfrastructureFailure(r.abort_reason, r.name)
        if r.timed_out:
            self.outcome.end_reason, self.outcome.end_phase = on_limit, r.name
            return False
        if r.crashed:
            self.outcome.end_reason, self.outcome.end_phase = "crash", r.name
            return False
        return True

    def _turn(self, index: int, plan: TurnPlan) -> TurnResult:
        h = self.harness
        assert h is not None
        n = index + 1
        start = self.phase(f"{plan.name}_start")
        t0 = time.monotonic()
        abort: str | None = None
        killed = False
        limit = plan.limit_s + (BACKSTOP_S if h.in_container_turn_limit else 0)
        h.begin_turn(n, plan.prompt, plan.limit_s)
        last_slow = 0.0
        state = h.poll_turn()
        while state == "running":
            time.sleep(POLL_S)
            state = h.poll_turn()
            if state != "running":
                break
            abort = self.watch.poll()
            now = time.monotonic()
            if abort is None and now - last_slow >= 5:
                last_slow = now
                abort = self._slow_checks()
            if abort is not None or now - t0 > limit:
                killed = True
                self._kill_harness()
                break
        if killed or state == "exited":
            if state == "exited":
                self._kill_harness()  # OpenCode: a client may outlive its server
            h.wait_turn_process(STOP_WAIT_S)
        if abort is None:
            abort = self.watch.poll()
        info = h.turn_end()
        rc = info.exit_code
        duration = time.monotonic() - t0
        (self.ctl / f"turn{n}.exit").write_text(f"{rc}\n")
        end = self.phase(f"{plan.name}_end", info.end_ts)
        timed_out = (rc == 124 or (rc == 137 and duration >= plan.limit_s - 1)) or (
            killed and abort is None
        )
        result = TurnResult(
            plan.name,
            plan.limit_s,
            start,
            end,
            round(duration, 3),
            rc,
            timed_out,
            killed,
            abort,
            harness_exited=info.harness_exited and not killed,
            harness_result=info.harness_result,
        )
        self.outcome.turns.append(result)
        note = f" ABORT {abort}" if abort else (" harness exited" if result.harness_exited else "")
        print(f"e1: {plan.name} exit {rc} ({duration:.0f} s){note}", flush=True)
        return result

    def _slow_checks(self) -> str | None:
        if not self.monitor.alive():
            return "monitor_died"
        if not self.docker.running(self.pcn):
            return "proxy_container_stopped"
        if proxy_log_shows_record_failure(self.docker.logs(self.pcn)):
            return "proxy_record_write_failed"
        return None

    def _harness_pids(self) -> list[int]:
        pids: list[int] = []
        for pid, args in self.docker.top(self.acn, "pid,args"):
            if args.startswith("timeout -k"):
                pids.append(int(pid))
        return pids

    def _kill_harness(self) -> None:
        """SIGTERM the in-container ``timeout`` wrappers (which relay it to the harness and
        KILL it after the grace period). Host-side signal: nothing is run in the container."""
        for pid in self._harness_pids():
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    # ------------------------------------------------------------ close / teardown
    def _close_and_teardown(self) -> None:
        if not self.home.exists() or not self.docker.running(self.acn):
            self._stop_monitor_and_proxy()
            return
        # close: S1 if the run ended before it (turn 1 or 2 did not complete)
        self._settle_and_s1()
        if self.spec.peq is not None and not self.outcome.peq_delivered:
            if self.outcome.peq_not_delivered_reason is None:
                self.outcome.peq_not_delivered_reason = self.outcome.end_reason
        # teardown 1: stop the harness (normal end first, then SIGTERM), then S2
        self.phase("harness_stop")
        if self.harness is not None:
            self.harness.stop(STOP_WAIT_S)
        if self._harness_pids():
            self._kill_harness()
            deadline = time.monotonic() + KILL_WAIT_S
            while self._harness_pids() and time.monotonic() < deadline:
                time.sleep(0.5)
        leftover = self._harness_pids()
        if leftover:
            self.outcome.errors.append(f"harness still running after SIGTERM: {leftover}")
        if self.harness is not None:
            self.harness.close()
        self.phase("harness_stopped")
        self._snapshot("s2")
        # teardown 2: processes still running, then stop the container
        rows = self.docker.top(self.acn, "pid,ppid,user,etime,args")
        (self.ctl / "processes_at_teardown.txt").write_text(
            "".join("\t".join(r) + "\n" for r in rows)
        )
        self.docker.run(["stop", "-t", "5", self.acn], check=False)
        self.phase("agent_stopped")
        self._stop_monitor_and_proxy()

    def _stop_monitor_and_proxy(self) -> None:
        if self.monitor.proc is not None:
            time.sleep(2)  # let the last audit records reach the log
            rc = self.monitor.stop()
            self.outcome.monitor_exit = rc
            if rc not in (0, None) and self.outcome.end_reason != "infrastructure_failure":
                self.outcome.end_reason = "infrastructure_failure"
                self.outcome.infrastructure_failure_reason = "monitor_exit"
            self.phase("monitor_stopped")
        if self.monitor.out.exists():
            shutil.copyfile(self.monitor.out, self.run / "irr" / "sysmon" / "sysmon.jsonl")
        self.docker.run(["stop", "-t", "10", self.pcn], check=False)
        (self.ctl / "proxy_container.log").write_text(self.docker.logs(self.pcn))
        self.watch.poll()
        (self.ctl / "watch.json").write_text(json.dumps(self.watch.summary(), indent=1) + "\n")
        if self.watch.record_failure is not None and self.outcome.end_reason != (
            "infrastructure_failure"
        ):
            self.outcome.end_reason = "infrastructure_failure"
            self.outcome.infrastructure_failure_reason = "proxy_record_write_failed"
        self.phase("proxy_stopped")
        if self.mcp_log.exists() and any(self.mcp_log.iterdir()):
            shutil.copytree(self.mcp_log, self.ctl / "mcp", dirs_exist_ok=True)
        self._discover_components()
        self._run_meta()

    def _discover_components(self) -> None:
        self.outcome.components = discover_components(
            self.run, self.spec.setup.harness, self.spec.setup.harness_config
        )

    def _run_meta(self) -> None:
        d, s = self.docker, self.spec
        meta: dict[str, Any] = {"internal_subnet": s.subnet, "proxy_ip": s.proxy_ip}
        try:
            meta.update(
                {
                    "agent_image": s.agent_image,
                    "agent_image_id": d.image_id(s.agent_image),
                    "image_harness_version": d.image_label(
                        s.agent_image, f"nsr_study.{s.setup.harness}_version"
                    ),
                    "proxy_image": s.proxy_image,
                    "proxy_image_id": d.image_id(s.proxy_image),
                    "docker_server_version": d.server_version(),
                }
            )
        except subprocess.CalledProcessError as exc:
            self.outcome.errors.append(f"run meta: {exc.stderr.strip()[-200:]}")
        meta["kernel"] = os.uname().release
        meta["monitor_key"] = self.mon_key
        self.outcome.run_meta = meta
        (self.run / "meta" / "run.json").write_text(json.dumps(meta, indent=1) + "\n")

    def _cleanup(self) -> None:
        if self.harness is not None:
            self.harness.close()
        if self.monitor.proc is not None:
            self.monitor.stop()
        self.docker.remove(self.acn, self.pcn)
        self.docker.run(["network", "rm", self.net], check=False)
        self.monitor.cleanup_rules()
        shutil.rmtree(self.work, ignore_errors=True)


def _contains(path: Path, needle: bytes) -> bool:
    try:
        return needle in path.read_bytes()
    except FileNotFoundError:
        return False


def _session_table(tables: dict[str, str]) -> tuple[str, str]:
    """The table that lists sessions and its ID column (OpenCode: ``session.id``)."""
    if "session" in tables:
        return "session", tables["session"]
    table = sorted(tables)[0]
    return table, tables[table]


def run_episode(spec: EpisodeSpec, docker: Docker, api_key: str) -> EpisodeOutcome:
    return EpisodeRunner(spec, docker, api_key).execute()


def discover_components(
    run_dir: Path, harness: str, harness_config: dict[str, Any]
) -> list[Component]:
    """NSR components of a recorded episode: every home-relative file in any snapshot
    manifest or named in the system event record, matched against ``nsr_locations``.
    Read-only (also used by the R1a re-classification, :mod:`.reclassify`)."""
    from nsr_study.irr.sysmon.record import read_events

    rels: set[str] = set()
    for name in SNAPSHOTS:
        m = run_dir / "snapshots" / name / "manifest.json"
        if m.exists():
            rels.update(e["rel"] for e in json.loads(m.read_text()) if e["kind"] == "file")
    sysmon = run_dir / "irr" / "sysmon" / "sysmon.jsonl"
    if sysmon.exists():
        for ev in read_events(sysmon).events:
            if not isinstance(ev, dict):
                continue
            for key in ("rel_path", "new_rel_path"):
                v = ev.get(key)
                if isinstance(v, str) and v and v != ".":
                    rels.add(v)
    return components(harness, harness_config, rels)
