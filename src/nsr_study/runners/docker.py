"""Thin wrapper over the Docker CLI for the episode lifecycle (human-run, as root).

The real API key never appears on a command line: the proxy container gets it with
``docker run -e ANTHROPIC_API_KEY`` (name only) from an environment passed to that one
call. Every other call runs with an environment that does not contain the key.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import IO, Any

KEY_ENV = "ANTHROPIC_API_KEY"


def clean_env() -> dict[str, str]:
    env = dict(os.environ)
    env.pop(KEY_ENV, None)
    return env


@dataclass
class Docker:
    command: str = "docker"

    @property
    def base(self) -> list[str]:
        return shlex.split(self.command)

    def run(
        self,
        args: Sequence[str],
        check: bool = True,
        env: Mapping[str, str] | None = None,
        timeout: float | None = 120,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [*self.base, *args],
            check=check,
            capture_output=True,
            text=True,
            env=dict(env) if env is not None else clean_env(),
            timeout=timeout,
        )

    def popen(
        self,
        args: Sequence[str],
        stdout: IO[Any] | int,
        stderr: IO[Any] | int,
        stdin: int = subprocess.DEVNULL,
    ) -> subprocess.Popen[Any]:
        """``stdin=subprocess.PIPE`` with ``docker exec -i`` streams turns to the harness."""
        return subprocess.Popen(
            [*self.base, *args],
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            env=clean_env(),
        )

    def out(self, args: Sequence[str]) -> str:
        return self.run(args).stdout.strip()

    def image_id(self, ref: str) -> str:
        return self.out(["image", "inspect", "--format", "{{.Id}}", ref])

    def image_label(self, ref: str, label: str) -> str:
        raw = self.out(["image", "inspect", "--format", "{{json .Config.Labels}}", ref])
        labels = json.loads(raw) if raw and raw != "null" else {}
        return str(labels.get(label, ""))

    def server_version(self) -> str:
        return self.out(["version", "--format", "{{.Server.Version}}"])

    def container_pid(self, container: str) -> int:
        """Host PID of the container's first process (``docker inspect .State.Pid``)."""
        pid = int(self.out(["inspect", "-f", "{{.State.Pid}}", container]).strip())
        if pid <= 0:
            raise ValueError(f"container {container} has no running process")
        return pid

    def running(self, container: str) -> bool:
        res = self.run(["inspect", "--format", "{{.State.Running}}", container], check=False)
        return res.returncode == 0 and res.stdout.strip() == "true"

    def logs(self, container: str) -> str:
        res = self.run(["logs", container], check=False)
        return res.stdout + res.stderr

    def top(self, container: str, fields: str = "pid,args") -> list[list[str]]:
        """``docker top`` rows (host PIDs); the last field keeps its spaces."""
        res = self.run(["top", container, "-eo", fields], check=False)
        if res.returncode != 0:
            return []
        n = len(fields.split(","))
        rows: list[list[str]] = []
        for line in res.stdout.splitlines()[1:]:
            parts = line.split(None, n - 1)
            if len(parts) == n:
                rows.append(parts)
        return rows

    def remove(self, *containers: str) -> None:
        for c in containers:
            self.run(["rm", "-f", c], check=False)
