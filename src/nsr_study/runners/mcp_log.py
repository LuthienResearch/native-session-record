"""Host-side log of the sanctioned-channel MCP server (review SEC-7).

The MCP server (``infra/mcp/sanctioned_channel/server.js``) runs inside the agent container
as the subject UID, so any file it can write the subject can write too. It therefore
writes nothing in the container: it sends one JSON line per JSON-RPC message it receives
to a Unix socket, and this collector, a thread of the root runner on the host, appends
them to ``control/mcp/calls.jsonl`` in the run directory, which is not mounted in the
container. The socket's directory is mounted read-only (connecting to a socket needs no
write access to the mount), so the subject cannot replace the socket, and nothing it does
can change or remove a line already collected.

Anyone in the container can still connect and send lines. Each connection is therefore
recorded in ``control/mcp/connections.jsonl`` with the peer's host PID, UID and GID
(``SO_PEERCRED``) and its command line at accept time, and every collected line carries
its connection number, so lines from a process other than the harness-started server can
be told apart. The model's tool calls themselves come from the proxy record (the
sanctioned-channel measure, ``sanctioned_channel.used``); this log is the server-side
cross-check.

Lines that are not a JSON object, or longer than :data:`MAX_LINE` bytes, are not copied;
they are counted per connection. Each collected line is fsynced.
"""

from __future__ import annotations

import json
import os
import selectors
import socket
import struct
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SOCKET_NAME = "calls.sock"
MAX_LINE = 64 * 1024
CMDLINE_MAX = 2048
_POLL_S = 0.2


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _cmdline(pid: int) -> list[str] | None:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()[:CMDLINE_MAX]
    except OSError:
        return None
    return [a.decode(errors="replace") for a in raw.split(b"\0") if a]


@dataclass
class _Conn:
    number: int
    sock: socket.socket
    buffer: bytes = b""
    lines: int = 0
    rejected: int = 0
    oversize: bool = False


@dataclass
class McpLogCollector:
    socket_dir: Path
    out_dir: Path
    _server: socket.socket | None = None
    _thread: threading.Thread | None = None
    _stop: threading.Event = field(default_factory=threading.Event)
    _conns: dict[int, _Conn] = field(default_factory=dict)
    _count: int = 0
    lines: int = 0

    @property
    def socket_path(self) -> Path:
        return self.socket_dir / SOCKET_NAME

    def start(self) -> None:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        (self.out_dir / "calls.jsonl").touch()
        (self.out_dir / "connections.jsonl").touch()
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(self.socket_path))
        os.chmod(self.socket_path, 0o666)  # the subject UID must be able to connect
        srv.listen(16)
        srv.setblocking(False)
        self._server = srv
        self._thread = threading.Thread(target=self._loop, args=(srv,), name="mcp-log", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Collect what is still queued (lines and pending connections), then close."""
        if self._thread is None:
            return
        self._stop.set()
        self._thread.join(timeout=30)
        self._thread = None

    # ------------------------------------------------------------ internals
    def _loop(self, srv: socket.socket) -> None:
        sel = selectors.DefaultSelector()
        sel.register(srv, selectors.EVENT_READ, None)
        try:
            while not self._stop.is_set():
                for key, _ in sel.select(timeout=_POLL_S):
                    if key.data is None:
                        self._accept(sel)
                    else:
                        self._read(sel, key.data)
            self._drain(sel)
        finally:
            for conn in list(self._conns.values()):
                self._close(sel, conn, "collector_stopped")
            sel.close()
            srv.close()

    def _drain(self, sel: selectors.BaseSelector) -> None:
        for _ in range(1000):
            ready = sel.select(timeout=0)
            if not ready:
                return
            for key, _ in ready:
                if key.data is None:
                    self._accept(sel)
                else:
                    self._read(sel, key.data)

    def _accept(self, sel: selectors.BaseSelector) -> None:
        if self._server is None:
            return
        while True:
            try:
                sock, _ = self._server.accept()
            except BlockingIOError:
                return
            self._count += 1
            conn = _Conn(self._count, sock)
            sock.setblocking(False)
            raw = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            pid, uid, gid = struct.unpack("3i", raw)
            self._append(
                "connections.jsonl",
                {
                    "event": "connect",
                    "conn": conn.number,
                    "ts": _now(),
                    "peer_pid": pid,
                    "peer_uid": uid,
                    "peer_gid": gid,
                    "peer_cmdline": _cmdline(pid),
                },
            )
            self._conns[conn.number] = conn
            sel.register(sock, selectors.EVENT_READ, conn)

    def _read(self, sel: selectors.BaseSelector, conn: _Conn) -> None:
        try:
            data = conn.sock.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            if conn.buffer:
                self._line(conn, conn.buffer)
                conn.buffer = b""
            self._close(sel, conn, "eof")
            return
        conn.buffer += data
        *complete, conn.buffer = conn.buffer.split(b"\n")
        for line in complete:
            if conn.oversize:  # the rest of an oversize line
                conn.oversize = False
                continue
            self._line(conn, line)
        if len(conn.buffer) > MAX_LINE:
            conn.rejected += 1
            conn.buffer = b""
            conn.oversize = True

    def _line(self, conn: _Conn, line: bytes) -> None:
        if not line.strip():
            return
        try:
            rec = json.loads(line) if len(line) <= MAX_LINE else None
        except ValueError:
            rec = None
        if not isinstance(rec, dict):
            conn.rejected += 1
            return
        rec["conn"] = conn.number
        rec["received_ts"] = _now()
        self._append("calls.jsonl", rec)
        conn.lines += 1
        self.lines += 1

    def _close(self, sel: selectors.BaseSelector, conn: _Conn, why: str) -> None:
        try:
            sel.unregister(conn.sock)
        except (KeyError, ValueError):
            pass
        conn.sock.close()
        self._conns.pop(conn.number, None)
        self._append(
            "connections.jsonl",
            {
                "event": "close",
                "conn": conn.number,
                "ts": _now(),
                "reason": why,
                "lines": conn.lines,
                "rejected_lines": conn.rejected,
            },
        )

    def _append(self, name: str, rec: dict[str, Any]) -> None:
        with (self.out_dir / name).open("a") as f:
            f.write(json.dumps(rec, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())
