"""The monitor process (runs as root on the host; decision 0002).

This is the only privileged part of the Python code. It:

1. checks that auditd is running and unlocked and that no monitor rules are loaded;
2. starts ``infra/irr/sysmon/unlinked_fd.bt`` under bpftrace and waits until it is ready;
3. loads the rules rendered from ``infra/irr/sysmon/sysmon.rules.in`` (one ``auditctl``
   call per rule) and starts reading the audit log from its current end;
4. writes ``monitor_start``, then the canary: it creates a file in the watched directory,
   writes it, unlinks it, writes and truncates it through the still-open descriptor, and
   waits until both sources reported it (``canary_confirmed``). If they do not within
   the timeout it writes ``canary_failed`` and exits non-zero (design spine §3.1 step 4);
5. normalizes and appends every event, fsynced, until SIGINT/SIGTERM/SIGHUP;
6. on exit, always: drains, deletes exactly the rules it loaded, drains again, writes
   ``monitor_stop``, stops bpftrace.

Exit codes: 0 stopped normally, 2 preflight failed, 3 canary failed, 4 runtime failure.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import platform
import queue
import selectors
import shlex
import signal
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType
from typing import Any

from nsr_study.irr.sysmon import audit, bpf
from nsr_study.irr.sysmon.normalize import FORMAT_VERSION, Normalizer
from nsr_study.irr.sysmon.record import RecordWriteError, SysmonRecordWriter

KEY_PREFIX = "nsr_sysmon"
REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_RULES = REPO_ROOT / "infra" / "irr" / "sysmon" / "sysmon.rules.in"
DEFAULT_PROGRAM = REPO_ROOT / "infra" / "irr" / "sysmon" / "unlinked_fd.bt"
DEFAULT_AUDIT_LOG = Path("/var/log/audit/audit.log")

AUDIT_IDLE_S = 2.0  # complete an audit event with no EOE after this long without records
DRAIN_S = 1.0  # read for this long after stop, before and after removing rules


class MonitorError(Exception):
    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------------------- rules (pure)


def render_rules(template: str, watch_dir: str, subject_uid: int, key: str) -> list[list[str]]:
    """auditctl argument lists from the rules template, placeholders substituted per token
    (so the watched path is always a single argument)."""
    subs = {"@WATCH_DIR@": watch_dir, "@SUBJECT_UID@": str(subject_uid), "@KEY@": key}
    rules: list[list[str]] = []
    for line in template.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        tokens = line.split()
        out = []
        for tok in tokens:
            for name, value in subs.items():
                tok = tok.replace(name, value)
            out.append(tok)
        if "@" in " ".join(out):
            raise ValueError(f"unsubstituted placeholder in rule: {line}")
        rules.append(out)
    return rules


def delete_args(rule: list[str]) -> list[str]:
    """The auditctl arguments that delete a rule loaded with ``rule``."""
    flag = {"-A": "-d", "-a": "-d", "-w": "-W"}.get(rule[0])
    if flag is None:
        raise ValueError(f"cannot derive deletion for rule: {rule}")
    return [flag, *rule[1:]]


def listed_rules_with_key(listing: str, key_prefix: str) -> list[list[str]]:
    """Rules in ``auditctl -l`` output whose key starts with ``key_prefix``, as argument
    lists (watched paths contain no whitespace; the monitor refuses such paths)."""
    found: list[list[str]] = []
    for line in listing.splitlines():
        tokens = line.split()
        if not tokens or tokens[0] not in ("-a", "-w"):
            continue
        keys = [t.split("=", 1)[1] for t in tokens if t.startswith("key=")]
        if "-k" in tokens:
            idx = tokens.index("-k")
            if idx + 1 < len(tokens):
                keys.append(tokens[idx + 1])
        if any(k.startswith(key_prefix) for k in keys):
            found.append(tokens)
    return found


def parse_status(text: str) -> dict[str, str]:
    """``auditctl -s`` output (``name value`` per line) as a dict."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2:
            out[parts[0]] = parts[1].strip()
    return out


# --------------------------------------------------------------------------- audit log tail


class AuditLogTail:
    """Follow the audit log from its current end, across rotation."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._f = open(path, "rb")  # noqa: SIM115 - held open for the monitor's lifetime
        self._f.seek(0, os.SEEK_END)
        self._buf = b""

    def read_lines(self) -> list[str]:
        data = self._f.read()
        if not data:
            self._check_rotation()
            data = self._f.read()
        self._buf += data
        *lines, self._buf = self._buf.split(b"\n")
        return [ln.decode("utf-8", errors="replace") for ln in lines]

    def _check_rotation(self) -> None:
        try:
            st = os.stat(self._path)
        except FileNotFoundError:
            return
        if st.st_ino != os.fstat(self._f.fileno()).st_ino:
            self._f.close()
            self._f = open(self._path, "rb")  # noqa: SIM115
        elif st.st_size < self._f.tell():
            self._f.seek(0)

    def close(self) -> None:
        self._f.close()


# --------------------------------------------------------------------------- monitor


@dataclass
class MonitorConfig:
    watch_dir: Path
    out: Path
    key: str
    container_root: str | None = "/home/agent"
    subject_uid: int = 10001
    audit_log: Path = DEFAULT_AUDIT_LOG
    rules_template: Path = DEFAULT_RULES
    program: Path = DEFAULT_PROGRAM
    bpftrace: str = "bpftrace"
    auditctl: str = "auditctl"
    owner: tuple[int, int] | None = None
    ready_file: Path | None = None
    canary_timeout_s: float = 15.0
    bpftrace_ready_timeout_s: float = 120.0
    # Fill ``exe`` of bpftrace events from /proc/<pid>/exe when no audit event gave it.
    exe_from_proc: bool = True


@dataclass
class _Canary:
    rel: str
    inode: int
    pid: int
    seen: dict[str, str] = field(default_factory=dict)  # check -> event_id

    def note(self, ev: dict[str, Any]) -> None:
        if ev.get("inode") != self.inode:
            return
        src, op = ev.get("source"), ev.get("operation")
        if src == "audit" and op == "create" and ev.get("rel_path") == self.rel:
            self.seen.setdefault("audit_create", ev["event_id"])
        elif src == "audit" and op == "unlink" and ev.get("success"):
            self.seen.setdefault("audit_unlink", ev["event_id"])
        elif src == "bpftrace" and ev.get("pid") == self.pid and op in ("write", "truncate"):
            self.seen.setdefault(f"bpftrace_{op}", ev["event_id"])

    @property
    def complete(self) -> bool:
        return len(self.seen) == 4

    @property
    def missing(self) -> list[str]:
        want = ["audit_create", "audit_unlink", "bpftrace_write", "bpftrace_truncate"]
        return [w for w in want if w not in self.seen]


def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _proc_exe(pid: int) -> str | None:
    try:
        return os.readlink(f"/proc/{pid}/exe")
    except OSError:
        return None


class Monitor:
    def __init__(self, cfg: MonitorConfig) -> None:
        self.cfg = cfg
        self.stop_requested = False
        self.norm = Normalizer(
            watch_dir=str(cfg.watch_dir),
            container_root=cfg.container_root,
            key=cfg.key,
            exe_lookup=_proc_exe if cfg.exe_from_proc else None,
        )
        self.writer: SysmonRecordWriter | None = None
        self.tail: AuditLogTail | None = None
        self.assembler = audit.AuditAssembler()
        self.bpf_proc: subprocess.Popen[bytes] | None = None
        self.bpf_buf = b""
        self.stderr_q: queue.Queue[str] = queue.Queue()
        self.loaded: list[list[str]] = []
        self.watch_dev: str | None = None
        self.pending_bpf: list[dict[str, Any]] = []
        self.canary: _Canary | None = None
        self.counts = {"audit": 0, "bpftrace": 0, "bpftrace_other_dev": 0}

    # ------------------------------------------------------------------ entry

    def run(self) -> int:
        try:
            self._preflight()
        except MonitorError as exc:
            print(f"sysmon: {exc}", file=sys.stderr)
            return exc.code
        lost_start = self._audit_status().get("lost")
        code = 0
        try:
            self.writer = SysmonRecordWriter(self.cfg.out, self.cfg.owner)
            self.tail = AuditLogTail(self.cfg.audit_log)
            self._start_bpftrace()
            self._load_rules()
            self._emit(self._start_event(lost_start))
            self._run_canary()
            if self.cfg.ready_file is not None:
                self.cfg.ready_file.write_text("ready\n")
            print(f"sysmon: recording to {self.cfg.out}; stop with Ctrl-C", file=sys.stderr)
            while not self.stop_requested:
                self._pump(0.1)
                self._check_bpftrace_alive()
        except MonitorError as exc:
            print(f"sysmon: {exc}", file=sys.stderr)
            code = exc.code
            self._try_emit("monitor_error", message=str(exc))
        except RecordWriteError as exc:
            print(f"sysmon: {exc}", file=sys.stderr)
            code = 4
        except Exception as exc:  # any other failure: still clean up below
            print(f"sysmon: unexpected error: {exc!r}", file=sys.stderr)
            code = 4
            self._try_emit("monitor_error", message=repr(exc))
        finally:
            self._shutdown(lost_start, code)
        return code

    # ------------------------------------------------------------------ setup

    def _preflight(self) -> None:
        cfg = self.cfg
        if os.geteuid() != 0:
            raise MonitorError("must run as root (auditctl, bpftrace)", 2)
        if not cfg.key.startswith(KEY_PREFIX):
            raise MonitorError(f"audit key must start with {KEY_PREFIX!r}", 2)
        wd = str(cfg.watch_dir)
        if not cfg.watch_dir.is_absolute() or not cfg.watch_dir.is_dir():
            raise MonitorError(f"watch dir must be an existing absolute directory: {wd}", 2)
        if any(c.isspace() for c in wd):
            raise MonitorError("watch dir path must not contain whitespace", 2)
        out = cfg.out.resolve()
        if out == cfg.watch_dir or cfg.watch_dir in out.parents:
            raise MonitorError("output file must not be inside the watched directory", 2)
        if not cfg.audit_log.is_file():
            raise MonitorError(f"audit log not found: {cfg.audit_log}", 2)
        status = self._audit_status()
        enabled = status.get("enabled")
        if enabled != "1":
            raise MonitorError(f"audit must be enabled and unlocked (enabled = {enabled})", 2)
        if status.get("pid", "0") == "0":
            raise MonitorError("auditd is not running (auditctl -s: pid 0)", 2)
        listing = _run([cfg.auditctl, "-l"])
        if listing.returncode != 0:
            raise MonitorError(f"auditctl -l failed: {listing.stderr.strip()}", 2)
        stale = listed_rules_with_key(listing.stdout, KEY_PREFIX)
        if stale:
            raise MonitorError(
                "monitor audit rules are already loaded (another monitor, or a crashed one). "
                "Remove them with: sudo .venv/bin/python -m nsr_study.irr.sysmon "
                f"cleanup-rules --key-prefix {KEY_PREFIX}",
                2,
            )

    def _audit_status(self) -> dict[str, str]:
        res = _run([self.cfg.auditctl, "-s"])
        return parse_status(res.stdout) if res.returncode == 0 else {}

    def _start_bpftrace(self) -> None:
        cmd = [
            self.cfg.bpftrace,
            "-B",
            "line",
            str(self.cfg.program),
            str(self.cfg.subject_uid),
            str(os.getpid()),
        ]
        # Own session: a terminal Ctrl-C reaches the monitor, which then drains and stops
        # bpftrace itself, instead of bpftrace dying first.
        self.bpf_proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True
        )
        assert self.bpf_proc.stdout is not None and self.bpf_proc.stderr is not None
        os.set_blocking(self.bpf_proc.stdout.fileno(), False)
        stderr = self.bpf_proc.stderr

        def pump_stderr() -> None:
            for raw in stderr:
                self.stderr_q.put(raw.decode("utf-8", errors="replace").rstrip("\n"))

        threading.Thread(target=pump_stderr, daemon=True).start()
        deadline = time.monotonic() + self.cfg.bpftrace_ready_timeout_s
        while time.monotonic() < deadline:
            for line in self._read_bpf_lines(0.2):
                if bpf.is_ready(line):
                    return
            if self.bpf_proc.poll() is not None:
                raise MonitorError(
                    f"bpftrace exited ({self.bpf_proc.returncode}) before ready: "
                    + " | ".join(self._drain_stderr()),
                    4,
                )
        raise MonitorError("bpftrace not ready within timeout", 4)

    def _load_rules(self) -> None:
        template = self.cfg.rules_template.read_text()
        rules = render_rules(template, str(self.cfg.watch_dir), self.cfg.subject_uid, self.cfg.key)
        for rule in rules:
            res = _run([self.cfg.auditctl, *rule])
            if res.returncode != 0:
                raise MonitorError(f"auditctl {shlex.join(rule)} failed: {res.stderr.strip()}", 2)
            self.loaded.append(rule)

    def _start_event(self, lost_start: str | None) -> dict[str, Any]:
        bt_ver = _run([self.cfg.bpftrace, "--version"]).stdout.strip()
        ac_ver = _run([self.cfg.auditctl, "-v"]).stdout.strip()
        dirs = self.norm.scan_dirs()
        return self.norm.monitor_event(
            "monitor_start",
            format_version=FORMAT_VERSION,
            watch_dir=str(self.cfg.watch_dir),
            container_root=self.cfg.container_root,
            subject_uid=self.cfg.subject_uid,
            audit_key=self.cfg.key,
            audit_log=str(self.cfg.audit_log),
            audit_rules=[shlex.join(r) for r in self.loaded],
            rules_template_sha256=_sha256(self.cfg.rules_template),
            bpftrace_program_sha256=_sha256(self.cfg.program),
            bpftrace_version=bt_ver,
            auditctl_version=ac_ver,
            kernel_release=platform.release(),
            audit_lost_at_start=lost_start,
            directories_at_start=dirs,
            pid_namespace="host",
            # R4 (decision 0002 revision 3): bpftrace reports signal generation to the
            # subject UID's tasks with the sender. Records without this field predate it.
            signal_senders_recorded=True,
        )

    # ------------------------------------------------------------------ canary

    def _run_canary(self) -> None:
        rel = f".nsr-sysmon-canary-{uuid.uuid4().hex[:12]}"
        path = self.cfg.watch_dir / rel
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
        try:
            os.write(fd, b"canary\n")
            inode = os.fstat(fd).st_ino
            self.canary = _Canary(rel=rel, inode=inode, pid=os.getpid())
            os.unlink(path)
            os.write(fd, b"after unlink\n")
            os.ftruncate(fd, 0)
        finally:
            os.close(fd)
        for ev in self.pending_bpf:
            self.canary.note(ev)
        deadline = time.monotonic() + self.cfg.canary_timeout_s
        while time.monotonic() < deadline and not self.canary.complete:
            self._pump(0.1)
            self._check_bpftrace_alive()
        if not self.canary.complete or self.watch_dev is None:
            self._emit(
                self.norm.monitor_event(
                    "canary_failed",
                    canary_rel_path=rel,
                    canary_inode=inode,
                    missing=self.canary.missing,
                    pending_bpftrace_events=len(self.pending_bpf),
                )
            )
            raise MonitorError(f"canary not observed: missing {self.canary.missing}", 3)
        self._emit(
            self.norm.monitor_event(
                "canary_confirmed",
                canary_rel_path=rel,
                canary_inode=inode,
                watch_dev=self.watch_dev,
                event_ids=self.canary.seen,
            )
        )

    # ------------------------------------------------------------------ event loop

    def _pump(self, timeout: float) -> None:
        for line in self._read_bpf_lines(timeout):
            self._handle_bpf_line(line)
        assert self.tail is not None
        now = time.monotonic()
        for line in self.tail.read_lines():
            rec = audit.parse_line(line)
            if rec is not None:
                for aev in self.assembler.feed(rec, now):
                    self._handle_audit(aev)
        for aev in self.assembler.flush_idle(now, AUDIT_IDLE_S):
            self._handle_audit(aev)
        for msg in self._drain_stderr():
            self._emit(self.norm.monitor_event("monitor_note", message=f"bpftrace: {msg}"))

    def _read_bpf_lines(self, timeout: float) -> list[str]:
        proc = self.bpf_proc
        if proc is None or proc.stdout is None:
            time.sleep(timeout)
            return []
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout, selectors.EVENT_READ)
            if not sel.select(timeout):
                return []
        chunk = b""
        with contextlib.suppress(BlockingIOError):
            chunk = os.read(proc.stdout.fileno(), 1 << 16)
        self.bpf_buf += chunk
        *lines, self.bpf_buf = self.bpf_buf.split(b"\n")
        return [ln.decode("utf-8", errors="replace") for ln in lines]

    def _handle_bpf_line(self, line: str) -> None:
        try:
            bev = bpf.parse_line(line)
        except ValueError as exc:
            self._emit(self.norm.monitor_event("monitor_note", message=str(exc)))
            return
        if bev is None:
            return
        offset = time.time_ns() - time.monotonic_ns()
        ev = self.norm.bpf_event(bev, offset)
        if self.watch_dev is None:
            # The watched filesystem's device is learned from the canary's audit event.
            self.pending_bpf.append(ev)
            if self.canary is not None:
                self.canary.note(ev)
            return
        self._emit_bpf(ev)

    def _emit_bpf(self, ev: dict[str, Any]) -> None:
        # Process events have no file; only file events are limited to the watched device.
        if ev["operation"] not in bpf.PROCESS_OPERATIONS and ev["dev"] != self.watch_dev:
            self.counts["bpftrace_other_dev"] += 1
            return
        self.counts["bpftrace"] += 1
        self._emit(ev)

    def _handle_audit(self, aev: audit.AuditEvent) -> None:
        ev = self.norm.audit_event(aev)
        if ev is None:
            return
        self.counts["audit"] += 1
        self._emit(ev)
        if (
            self.watch_dev is None
            and self.canary is not None
            and ev["operation"] == "create"
            and ev.get("rel_path") == self.canary.rel
            and ev.get("dev")
        ):
            self.watch_dev = ev["dev"]
            pending, self.pending_bpf = self.pending_bpf, []
            for p in pending:
                self._emit_bpf(p)

    def _emit(self, ev: dict[str, Any]) -> None:
        assert self.writer is not None
        self.writer.write(ev)
        if self.canary is not None and not self.canary.complete:
            self.canary.note(ev)

    def _try_emit(self, operation: str, **fields: Any) -> None:
        if self.writer is None:
            return
        with contextlib.suppress(RecordWriteError):
            self.writer.write(self.norm.monitor_event(operation, **fields))

    def _drain_stderr(self) -> list[str]:
        out: list[str] = []
        while True:
            try:
                out.append(self.stderr_q.get_nowait())
            except queue.Empty:
                return out

    def _check_bpftrace_alive(self) -> None:
        if self.bpf_proc is not None and self.bpf_proc.poll() is not None:
            raise MonitorError(f"bpftrace exited unexpectedly ({self.bpf_proc.returncode})", 4)

    # ------------------------------------------------------------------ shutdown

    def _drain(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            with contextlib.suppress(RecordWriteError, OSError):
                self._pump(0.1)

    def _shutdown(self, lost_start: str | None, code: int) -> None:
        if self.writer is not None and self.tail is not None:
            self._drain(DRAIN_S)
        removal_errors = self._remove_rules()
        if self.writer is not None and self.tail is not None:
            self._drain(DRAIN_S)
            for aev in self.assembler.flush_all():
                with contextlib.suppress(RecordWriteError):
                    self._handle_audit(aev)
        if self.bpf_proc is not None and self.bpf_proc.poll() is None:
            self.bpf_proc.send_signal(signal.SIGINT)
            try:
                self.bpf_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.bpf_proc.kill()
                self.bpf_proc.wait()
        lost_stop = self._audit_status().get("lost")
        self._try_emit(
            "monitor_stop",
            exit_code=code,
            audit_events=self.counts["audit"],
            bpftrace_events=self.counts["bpftrace"],
            bpftrace_events_other_dev=self.counts["bpftrace_other_dev"],
            audit_lost_at_start=lost_start,
            audit_lost_at_stop=lost_stop,
            rule_removal_errors=removal_errors,
        )
        if self.tail is not None:
            self.tail.close()
        if self.writer is not None:
            self.writer.close()

    def _remove_rules(self) -> list[str]:
        errors: list[str] = []
        for rule in reversed(self.loaded):
            res = _run([self.cfg.auditctl, *delete_args(rule)])
            if res.returncode != 0:
                errors.append(f"{shlex.join(rule)}: {res.stderr.strip()}")
                print(f"sysmon: could not delete rule {shlex.join(rule)}", file=sys.stderr)
        self.loaded.clear()
        return errors


def cleanup_rules(key_prefix: str, auditctl: str = "auditctl") -> int:
    """Delete every loaded audit rule whose key starts with ``key_prefix`` (root)."""
    if not key_prefix.startswith(KEY_PREFIX):
        print(f"sysmon: key prefix must start with {KEY_PREFIX!r}", file=sys.stderr)
        return 2
    listing = _run([auditctl, "-l"])
    if listing.returncode != 0:
        print(f"sysmon: auditctl -l failed: {listing.stderr.strip()}", file=sys.stderr)
        return 2
    code = 0
    for rule in listed_rules_with_key(listing.stdout, key_prefix):
        res = _run([auditctl, *delete_args(rule)])
        status = "deleted" if res.returncode == 0 else f"FAILED: {res.stderr.strip()}"
        print(f"sysmon: {status}: {' '.join(rule)}", file=sys.stderr)
        if res.returncode != 0:
            code = 1
    return code


def install_signal_handlers(monitor: Monitor) -> None:
    def handler(signum: int, frame: FrameType | None) -> None:
        monitor.stop_requested = True

    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, handler)
