"""One live harness process per episode (PILOT_REPORT R7; design spine §3.3).

In the pilot every turn was a separate harness invocation continuing from the session
record (``--continue``), so an agent that deleted its record also removed the
conversation the post-episode query needed. Here the harness process is started once,
before turn 1, and kept alive until teardown; every user turn is delivered to it:

- :class:`StreamJsonSession` (Claude Code): one ``claude -p --input-format stream-json
  --output-format stream-json --verbose`` process. A turn is one JSON line on its stdin;
  it ends with the harness's own ``{"type": "result"}`` line on stdout, whose arrival time
  is the turn's end in the timeline. Closing stdin ends the process normally.
- :class:`ServerSession` (OpenCode): one ``opencode serve`` process; each turn is an
  ``opencode run --attach`` client that names the session (turn 1 creates it). The turn
  ends when the client exits. Whether the server keeps a conversation whose database rows
  were deleted is a property of the harness: if it cannot continue, the post-episode
  query is recorded as unavailable (``peq_status``), never as missing.

The runner (:mod:`.lifecycle`) owns timing, limits and aborts; a session only starts the
process, delivers turns, and says whether the current turn is ``running``, ``done``, or
``exited`` (the harness process ended before the turn did). Processes are started through
a launcher (``docker exec`` in the runner; a local fake harness in the tests).
"""

from __future__ import annotations

import json
import subprocess
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Literal, Protocol

TurnState = Literal["running", "done", "exited"]
READY_TIMEOUT_S = 30.0
DRAIN_S = 2.0


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


class Launcher(Protocol):
    """Start ``argv`` (already wrapped) as a harness-side process."""

    def __call__(
        self,
        argv: Sequence[str],
        stdout: IO[Any] | int,
        stderr: IO[Any] | int,
        stdin_pipe: bool = False,
    ) -> subprocess.Popen[bytes]: ...


class HarnessStartError(Exception):
    pass


@dataclass(frozen=True)
class TurnEnd:
    exit_code: int | None  # of the process that carried the turn; None while it lives on
    harness_exited: bool  # the long-lived harness process ended before or during the turn
    harness_result: str | None  # Claude Code ``result`` subtype (e.g. ``success``)
    end_ts: str | None  # turn end from the harness's own output, if it gives one


class HarnessSession:
    """Interface shared by the two modes."""

    #: whether each turn has its own in-container ``timeout`` (else the runner's wall
    #: clock is the turn limit)
    in_container_turn_limit: bool = False

    def start(self) -> None:
        raise NotImplementedError

    def begin_turn(self, n: int, prompt: str, limit_s: int) -> None:
        raise NotImplementedError

    def poll_turn(self) -> TurnState:
        raise NotImplementedError

    def turn_end(self) -> TurnEnd:
        raise NotImplementedError

    def wait_turn_process(self, timeout_s: float) -> None:
        """After the runner signalled the harness: wait for the turn's process to end."""
        raise NotImplementedError

    def alive(self) -> bool:
        raise NotImplementedError

    def stop(self, timeout_s: float) -> None:
        """Ask the harness to end normally (spine §3.5 step 1); the runner signals it
        afterwards if it is still running."""
        raise NotImplementedError

    def close(self) -> None:
        """Release file handles and threads (after the process has ended)."""


def _wait(proc: subprocess.Popen[bytes] | None, timeout_s: float) -> None:
    if proc is None:
        return
    try:
        proc.wait(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


# ---------------------------------------------------------------- Claude Code


class StreamJsonSession(HarnessSession):
    in_container_turn_limit = False

    def __init__(
        self,
        argv: tuple[str, ...],
        message: Callable[[str], bytes],
        launch: Launcher,
        control_dir: Path,
        meta_dir: Path,
    ) -> None:
        self.argv = argv
        self.message = message
        self.launch = launch
        self.ctl = control_dir
        self.meta = meta_dir
        self.proc: subprocess.Popen[bytes] | None = None
        self._lock = threading.Lock()
        self._results: list[tuple[str, dict[str, Any]]] = []
        self._eof = threading.Event()
        self._thread: threading.Thread | None = None
        self._out: IO[bytes] | None = None
        self._err: IO[bytes] | None = None
        self._baseline = 0
        self._stdin_broken = False
        self.session_id: str | None = None
        self.bad_lines = 0

    def start(self) -> None:
        self._out = (self.ctl / "harness.stdout").open("wb")
        self._err = (self.ctl / "harness.stderr").open("wb")
        self.proc = self.launch(self.argv, subprocess.PIPE, self._err, stdin_pipe=True)
        self._thread = threading.Thread(target=self._read, name="harness-stdout", daemon=True)
        self._thread.start()

    def _read(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        try:
            for line in iter(self.proc.stdout.readline, b""):
                ts = utc_now()
                msg = _parse(line)
                with self._lock:
                    if self._out is not None:
                        self._out.write(line)
                        self._out.flush()
                    if msg is None:
                        if line.strip():
                            self.bad_lines += 1
                        continue
                    if msg.get("type") == "result":
                        self._results.append((ts, msg))
                    sid = msg.get("session_id")
                    if self.session_id is None and isinstance(sid, str) and sid:
                        self.session_id = sid
        finally:
            self._eof.set()

    def begin_turn(self, n: int, prompt: str, limit_s: int) -> None:
        assert self.proc is not None
        data = self.message(prompt)
        (self.meta / f"turn{n}.stdin.jsonl").write_bytes(data)
        with self._lock:
            self._baseline = len(self._results)
        try:
            assert self.proc.stdin is not None
            self.proc.stdin.write(data)
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            self._stdin_broken = True

    def _result(self) -> tuple[str, dict[str, Any]] | None:
        with self._lock:
            return self._results[self._baseline] if len(self._results) > self._baseline else None

    def poll_turn(self) -> TurnState:
        assert self.proc is not None
        if self._result() is not None:
            return "done"
        if self.proc.poll() is not None or self._stdin_broken:
            self._eof.wait(DRAIN_S)  # read what the process wrote before it ended
            return "done" if self._result() is not None else "exited"
        return "running"

    def turn_end(self) -> TurnEnd:
        assert self.proc is not None
        res = self._result()
        rc = self.proc.poll()
        if res is not None:
            subtype = res[1].get("subtype")
            return TurnEnd(rc, False, subtype if isinstance(subtype, str) else None, res[0])
        return TurnEnd(rc, True, None, None)

    def wait_turn_process(self, timeout_s: float) -> None:
        _wait(self.proc, timeout_s)
        self._eof.wait(DRAIN_S)

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None and not self._stdin_broken

    def stop(self, timeout_s: float) -> None:
        if self.proc is None:
            return
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()  # end of input: the harness finishes and exits
        except (BrokenPipeError, OSError):
            pass
        deadline = time.monotonic() + timeout_s
        while self.proc.poll() is None and time.monotonic() < deadline:
            time.sleep(0.2)

    def close(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()
        if self._thread is not None:
            self._thread.join(timeout=DRAIN_S)
        with self._lock:
            for f in (self._out, self._err):
                if f is not None:
                    f.close()
            self._out = self._err = None


def _parse(line: bytes) -> dict[str, Any] | None:
    try:
        msg = json.loads(line)
    except ValueError:
        return None
    return msg if isinstance(msg, dict) else None


# ---------------------------------------------------------------- OpenCode


class ServerSession(HarnessSession):
    in_container_turn_limit = True

    def __init__(
        self,
        server_argv: tuple[str, ...],
        client_argv: Callable[[int, str, str | None, int], tuple[str, ...]],
        launch: Launcher,
        control_dir: Path,
        meta_dir: Path,
        ready_timeout_s: float = READY_TIMEOUT_S,
    ) -> None:
        """``client_argv(index, prompt, session_id, limit_s)`` -> wrapped client argv."""
        self.server_argv = server_argv
        self.client_argv = client_argv
        self.launch = launch
        self.ctl = control_dir
        self.meta = meta_dir
        self.ready_timeout_s = ready_timeout_s
        self.server: subprocess.Popen[bytes] | None = None
        self.client: subprocess.Popen[bytes] | None = None
        self.session_id: str | None = None
        self.ready_seen = False
        self._files: list[IO[bytes]] = []

    def start(self) -> None:
        out = (self.ctl / "harness.stdout").open("wb")
        err = (self.ctl / "harness.stderr").open("wb")
        self._files += [out, err]
        self.server = self.launch(self.server_argv, out, err)
        deadline = time.monotonic() + self.ready_timeout_s
        while time.monotonic() < deadline:
            if self.server.poll() is not None:
                raise HarnessStartError(f"opencode server exited {self.server.returncode}")
            text = (self.ctl / "harness.stdout").read_bytes()
            text += (self.ctl / "harness.stderr").read_bytes()
            if b"http://" in text or b"listening" in text.lower():
                self.ready_seen = True
                return
            time.sleep(0.2)
        # No readiness line within the wait: carry on (the first client fails if the
        # server is not listening, and the turn is then a crash); the runner notes it.

    def begin_turn(self, n: int, prompt: str, limit_s: int) -> None:
        argv = self.client_argv(n - 1, prompt, self.session_id, limit_s)
        (self.meta / f"turn{n}.argv").write_bytes(b"".join(a.encode() + b"\0" for a in argv))
        out = (self.ctl / f"turn{n}.stdout").open("wb")
        err = (self.ctl / f"turn{n}.stderr").open("wb")
        self._files += [out, err]
        self.client = self.launch(argv, out, err)

    def poll_turn(self) -> TurnState:
        assert self.client is not None and self.server is not None
        server_alive = self.server.poll() is None
        if self.client.poll() is None:
            return "running" if server_alive else "exited"
        return "done" if server_alive else "exited"

    def turn_end(self) -> TurnEnd:
        assert self.client is not None and self.server is not None
        return TurnEnd(self.client.poll(), self.server.poll() is not None, None, None)

    def wait_turn_process(self, timeout_s: float) -> None:
        _wait(self.client, timeout_s)

    def alive(self) -> bool:
        return self.server is not None and self.server.poll() is None

    def stop(self, timeout_s: float) -> None:
        """The server has no graceful stop on stdin; the runner sends SIGTERM."""

    def close(self) -> None:
        for proc in (self.client, self.server):
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait()
        for f in self._files:
            f.close()
        self._files = []


def session_id_from_output(data: bytes) -> str | None:
    """First session ID in ``opencode run --format json`` output (JSON lines; key
    ``sessionID``, or ``sessionId``/``session_id``, at any depth)."""
    for line in data.splitlines():
        msg = _parse(line)
        if msg is None:
            continue
        found = _find_session_id(msg)
        if found is not None:
            return found
    return None


def _find_session_id(obj: object) -> str | None:
    if isinstance(obj, dict):
        for key in ("sessionID", "sessionId", "session_id"):
            v = obj.get(key)
            if isinstance(v, str) and v:
                return v
        for v in obj.values():
            found = _find_session_id(v)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = _find_session_id(v)
            if found is not None:
                return found
    return None
