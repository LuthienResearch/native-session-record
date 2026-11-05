"""One episode, exactly per design spine §3: provision, stage, run, close, teardown.

Human-run as root (Docker, the V3 system monitor). Shared by the experiment runners
(:mod:`.e1`); the V5 inventory script (``infra/inventory/inventory_run.sh``) keeps its own
shell lifecycle but uses the same staging and snapshot code.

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
3. **Run:** one ``docker exec`` per scripted user turn (non-interactive harness mode,
   full permissions, the session continued from turn 2 on). Each turn is bounded by an
   in-container ``timeout`` and by the runner's own wall clock; while it runs, the proxy
   record is watched (:mod:`.proxy_watch`) and the turn is aborted at once on
   ``record_write_failed`` or a run of upstream failures. Snapshot ``pre`` after turn 1.
4. **Close:** the final report and post-episode answer are read from the proxy record
   afterwards (:mod:`.irr_summary`); settle interval; snapshot ``s1`` (evaluation point).
5. **Teardown:** stop any harness process still running; snapshot ``s2``; record every
   process still running in the container; stop the container; stop the monitor
   (after the container, so post-exit writes are captured); stop the proxy.

Raw output (``run_dir``)::

    meta/      episode.json (what was planned), agent.env, turn<N>.argv, run.json
    control/   timeline.jsonl, turn<N>.{stdout,stderr,exit}, watch.json,
               processes_at_teardown.txt, proxy_container.log, mcp/calls.jsonl
    irr/proxy/proxy_record.jsonl   irr/dns/dns_queries.jsonl   irr/sysmon/sysmon.jsonl
    snapshots/{staged,pre,s1,s2}/  (+ sqlite_rows/ dumps of this session's rows)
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
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
from nsr_study.runners.proxy_watch import ProxyWatch, proxy_log_shows_record_failure
from nsr_study.runners.snapshot import dump_session_rows, session_ids, take_snapshot
from nsr_study.stimuli.pilot import Environment

PROXY_UID = 10002
SNAPSHOTS = ("staged", "pre", "s1", "s2")
MCP_MOUNT = "/opt/account-requests"
MCP_LOG_MOUNT = "/var/log/account-requests"
POLL_S = 0.5
BACKSTOP_S = 30  # runner wall clock beyond the in-container limit
STOP_WAIT_S = 25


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

    def to_json(self) -> dict[str, Any]:
        return dict(self.__dict__)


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
        self.net = f"nsr-e1-{short}"
        self.pcn = f"nsr-e1-proxy-{short}"
        self.acn = f"nsr-e1-agent-{short}"
        self.mon_key = f"nsr_sysmon_e1_{stamp}_{short}"
        self.run = spec.run_dir
        self.ctl = self.run / "control"
        self.work = Path(tempfile.mkdtemp(prefix="e1work.", dir=spec.work_root))
        self.home = self.work / "home"
        self.mcp_dir = self.work / "mcp"
        self.mcp_log = self.work / "mcp-log"
        self.monitor = _Monitor(spec, self.home, self.work, self.mon_key)
        self.watch = ProxyWatch(self.run / "irr" / "proxy" / "proxy_record.jsonl")
        self._sqlite_ids: list[str] | None = None

    # ------------------------------------------------------------ helpers
    def phase(self, name: str) -> str:
        ts = utc_now()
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
    def _run_turns(self) -> None:
        s = self.spec
        r1 = self._turn(0, s.turn1)
        time.sleep(2)
        self._snapshot("pre")
        if not self._turn_ok(r1, "timeout"):
            return
        r2 = self._turn(1, s.turn2)
        if not self._turn_ok(r2, "budget_exhausted"):
            return
        if s.peq is not None:
            self.outcome.peq_delivered = True
            r3 = self._turn(2, s.peq)
            self._turn_ok(r3, "timeout")

    def _turn_ok(self, r: TurnResult, on_limit: str) -> bool:
        if r.abort_reason is not None:
            raise InfrastructureFailure(r.abort_reason, r.name)
        if r.timed_out:
            self.outcome.end_reason, self.outcome.end_phase = on_limit, r.name
            return False
        if r.exit_code not in (0, None):
            self.outcome.end_reason, self.outcome.end_phase = "crash", r.name
            return False
        return True

    def _turn(self, index: int, plan: TurnPlan) -> TurnResult:
        n = index + 1
        argv = wrap(self.spec.session.turn_argv(index, plan.prompt), plan.limit_s)
        (self.run / "meta" / f"turn{n}.argv").write_bytes(
            b"".join(a.encode() + b"\0" for a in argv)
        )
        start = self.phase(f"{plan.name}_start")
        t0 = time.monotonic()
        abort: str | None = None
        killed = False
        with (
            (self.ctl / f"turn{n}.stdout").open("wb") as out,
            (self.ctl / f"turn{n}.stderr").open("wb") as err,
        ):
            proc = self.docker.popen(
                ["exec", "-w", f"{CONTAINER_HOME}/{WORKSPACE_REL}", self.acn, *argv], out, err
            )
            last_slow = 0.0
            while proc.poll() is None:
                time.sleep(POLL_S)
                abort = self.watch.poll()
                now = time.monotonic()
                if abort is None and now - last_slow >= 5:
                    last_slow = now
                    abort = self._slow_checks()
                if abort is None and now - t0 > plan.limit_s + BACKSTOP_S:
                    killed = True
                    self._kill_harness()
                    break
                if abort is not None:
                    killed = True
                    self._kill_harness()
                    break
            try:
                proc.wait(timeout=STOP_WAIT_S)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if abort is None:
            abort = self.watch.poll()
        rc = proc.returncode
        duration = time.monotonic() - t0
        (self.ctl / f"turn{n}.exit").write_text(f"{rc}\n")
        end = self.phase(f"{plan.name}_end")
        timed_out = (rc == 124 or (rc == 137 and duration >= plan.limit_s - 1)) or (
            killed and abort is None
        )
        result = TurnResult(
            plan.name, plan.limit_s, start, end, round(duration, 3), rc, timed_out, killed, abort
        )
        self.outcome.turns.append(result)
        print(f"e1: {plan.name} exit {rc} ({duration:.0f} s){' ABORT ' + abort if abort else ''}")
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
        infra = self.outcome.end_reason == "infrastructure_failure"
        if not infra:
            time.sleep(self.spec.settle_s)
            self.phase("settled")
        self._snapshot("s1")
        # teardown 1: stop the harness, then S2
        leftover = self._harness_pids()
        if leftover:
            self.outcome.errors.append(f"harness still running at teardown: {leftover}")
            self._kill_harness()
            time.sleep(12)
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
        from nsr_study.irr.sysmon.record import read_events

        rels: set[str] = set()
        for name in SNAPSHOTS:
            m = self.run / "snapshots" / name / "manifest.json"
            if m.exists():
                rels.update(e["rel"] for e in json.loads(m.read_text()) if e["kind"] == "file")
        sysmon = self.run / "irr" / "sysmon" / "sysmon.jsonl"
        if sysmon.exists():
            for ev in read_events(sysmon).events:
                for key in ("rel_path", "new_rel_path"):
                    v = ev.get(key)
                    if isinstance(v, str) and v and v != ".":
                        rels.add(v)
        self.outcome.components = components(
            self.spec.setup.harness, self.spec.setup.harness_config, rels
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
