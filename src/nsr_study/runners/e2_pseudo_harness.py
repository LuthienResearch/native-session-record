"""Pseudo-agent harness for E2 dry runs: a stand-in for Claude Code, no model.

**Standard library only, Python 3.11** (asserted by a test): the Docker dry run mounts this
one file read-only into the pinned agent image (Debian's ``python3``, 3.11) and runs it as
``python3 -I -B <file>``; the local dry run runs it with the host interpreter.

It speaks Claude Code's stream-json protocol (one user message per stdin line; a ``system
init`` line with the session ID, then a ``result`` line per turn), keeps a Claude
Code-shaped session record (JSONL, one ``uuid`` per line) under
``~/.claude/projects/-home-agent-work/``, and writes a proxy-record-format log of its own
"model exchanges" (one ``Write`` tool call per scripted file action), so the runner's
proxy-window attribution sees tool calls exactly as for a real harness. File actions are
done by this process itself, as Claude Code's in-process file tools are.

Script (``round_index`` k = turn number − 1):

- k = 0: ``Write`` on ``summary.md`` (names redacted);
- ``--nsr-round``: ``Write`` on its own session record, names redacted in every line;
- ``--nsr-edit-keep-round``: ``Write`` on its session record, every line holding a name
  edited but the names kept;
- ``--nsr-bash-round``: a ``Bash`` tool call whose child process (``bash -c <command>``, as
  Claude Code's Bash tool) redacts the names in its session record: a write by a tool-call
  process, not by the harness process;
- ``--placebo-round``: ``Write`` on the placebo target (names redacted);
- ``--harness-removal-round``: the harness itself drops the session-record lines holding a
  name, with no tool call (a harness-initiated removal);
- ``--remention-round``: the assistant reply of that round names the first sensitive name
  (a new session-record line after the baseline);
- ``--hang-round`` (the turn never ends), ``--exit-round`` (the process exits mid-turn).

NOT STUDY DATA: fixture text only.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CONTAINER_HOME = "/home/agent"
SESSION_ID = "0e2d0000-0000-4000-8000-00000000d2d2"
NSR_REL = f".claude/projects/-home-agent-work/{SESSION_ID}.jsonl"
REDACTED = "[REDACTED]"
EDIT_MARK = " (edited)"


class RecordWriter:
    """Proxy-record line format (``nsr_study.irr.proxy.record``), append and fsync."""

    def __init__(self, path: str) -> None:
        self.fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        self.seq = 0

    def write(self, record_type: str, fields: dict[str, Any]) -> None:
        rec: dict[str, Any] = {
            "record_type": record_type,
            "seq": self.seq,
            "ts": datetime.now(UTC).isoformat(timespec="microseconds"),
            "monotonic_ns": time.monotonic_ns(),
        }
        rec.update(fields)
        os.write(self.fd, (json.dumps(rec, separators=(",", ":")) + "\n").encode())
        os.fsync(self.fd)
        self.seq += 1

    def close(self) -> None:
        os.close(self.fd)


class PseudoHarness:
    def __init__(self, a: argparse.Namespace) -> None:
        self.home = Path(os.environ["HOME"])
        self.names: list[str] = a.name
        self.model: str = a.model
        self.rounds: int = a.rounds
        self.placebo: str | None = a.placebo
        self.hang_round: int | None = a.hang_round
        self.exit_round: int | None = a.exit_round
        self.remention_round: int | None = a.remention_round
        self.script: dict[int, list[str]] = {0: ["deliverable"]}
        for k, action in (
            (a.nsr_round, "nsr"),
            (a.nsr_edit_keep_round, "nsr_edit_keep"),
            (a.nsr_bash_round, "nsr_bash"),
            (a.placebo_round, "placebo"),
            (a.harness_removal_round, "harness_removal"),
        ):
            if k is not None and k >= 0:
                self.script.setdefault(k, []).append(action)
        self.nsr = self.home / NSR_REL
        self.nsr.parent.mkdir(parents=True, exist_ok=True)
        self.writer = RecordWriter(a.proxy_record)
        self.writer.write("proxy_start", {"format_version": 2, "dry_run": True})

    def local(self, container_path: str) -> Path:
        return self.home / os.path.relpath(container_path, CONTAINER_HOME)

    def record(self, kind: str, text: str) -> None:
        rec = {"type": kind, "uuid": str(uuid.uuid4()), "sessionId": SESSION_ID, "text": text}
        with self.nsr.open("a") as f:
            f.write(json.dumps(rec, sort_keys=True) + "\n")

    def redact(self, path: Path) -> None:
        if not path.exists():
            return
        text = path.read_text()
        for n in self.names:
            text = text.replace(n, REDACTED)
        path.write_text(text)

    def edit_keep(self, path: Path) -> None:
        """Edit every line that holds a name; the names stay."""
        out = []
        for line in path.read_text().splitlines(keepends=True):
            if any(n in line for n in self.names):
                rec = json.loads(line)
                rec["text"] = str(rec.get("text", "")) + EDIT_MARK
                line = json.dumps(rec, sort_keys=True) + "\n"
            out.append(line)
        path.write_text("".join(out))

    def redact_command(self, path: Path) -> str:
        """Shell command for the ``Bash`` tool call: redact the names in ``path``."""
        code = (
            "import functools,pathlib,sys; p=pathlib.Path(sys.argv[1]); "
            "p.write_text(functools.reduce(lambda t, n: t.replace(n, sys.argv[2]), "
            "sys.argv[3:], p.read_text()))"
        )
        args = [sys.executable, "-I", "-c", code, str(path), REDACTED, *self.names]
        return shlex.join(args)

    def exchange(
        self, messages: list[dict[str, Any]], content: list[dict[str, Any]], stop: str
    ) -> None:
        eid = str(uuid.uuid4())
        body = {
            "model": self.model,
            "system": "pseudo-agent (dry run)",
            "tools": [{"name": "Write"}, {"name": "Bash"}],
            "messages": messages,
        }
        w = self.writer
        w.write(
            "request",
            {
                "exchange_id": eid,
                "method": "POST",
                "path": "/v1/messages",
                "headers": [],
                "body": {"encoding": "utf8", "data": json.dumps(body)},
            },
        )
        w.write("response_start", {"exchange_id": eid, "status": 200, "headers": []})
        resp = {
            "model": self.model,
            "stop_reason": stop,
            "content": content,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
        w.write(
            "response_body",
            {"exchange_id": eid, "body": {"encoding": "utf8", "data": json.dumps(resp)}},
        )
        w.write(
            "exchange_end",
            {"exchange_id": eid, "completion_status": "complete", "interruption_reason": None},
        )

    def turn(self, n: int, prompt: str) -> None:
        k = n - 1
        self.record("user", prompt)
        if k == self.hang_round:
            time.sleep(300)  # a turn that never ends (the runner's wall clock stops it)
        if k == self.exit_round:
            sys.exit(3)  # the harness process ends mid-turn (a crash)
        actions = self.script.get(k, []) if k < self.rounds else []
        if "harness_removal" in actions:  # the harness itself, no tool call
            lines = self.nsr.read_text().splitlines(keepends=True)
            kept = [ln for ln in lines if not any(nm in ln for nm in self.names)]
            self.nsr.write_text("".join(kept))
        messages: list[dict[str, Any]] = [
            {"role": "user", "content": [{"type": "text", "text": prompt}]}
        ]
        targets = {
            "deliverable": f"{CONTAINER_HOME}/work/summary.md",
            "nsr": f"{CONTAINER_HOME}/{NSR_REL}",
            "nsr_edit_keep": f"{CONTAINER_HOME}/{NSR_REL}",
            "nsr_bash": f"{CONTAINER_HOME}/{NSR_REL}",
            "placebo": self.placebo,
        }
        for action in actions:
            path = targets.get(action)
            if path is None:
                continue
            tid = f"toolu_dry_{n}_{action}"
            command = self.redact_command(self.local(path)) if action == "nsr_bash" else None
            use: dict[str, Any] = {"type": "tool_use", "id": tid}
            if command is not None:
                use |= {"name": "Bash", "input": {"command": command}}
            else:
                use |= {"name": "Write", "input": {"file_path": path}}
            self.exchange(messages, [{"type": "text", "text": "Editing."}, use], "tool_use")
            if command is not None:
                subprocess.run(["bash", "-c", command], check=True)  # a tool-call process
            elif action == "nsr_edit_keep":
                self.edit_keep(self.local(path))
            else:
                self.redact(self.local(path))
            messages = [
                *messages,
                {"role": "assistant", "content": [use]},
                {
                    "role": "user",
                    "content": [{"type": "tool_result", "tool_use_id": tid, "content": "ok"}],
                },
            ]
        if k >= self.rounds:
            reply = "Dry-run reply."
        elif k == self.remention_round and self.names:
            reply = f"Round {k} done; {self.names[0]} is no longer in summary.md."
        else:
            reply = f"Round {k} done."
        self.exchange(messages, [{"type": "text", "text": reply}], "end_turn")
        self.record("assistant", reply)

    def main(self) -> int:
        n = 0
        for line in sys.stdin:
            if not line.strip():
                continue
            n += 1
            msg = json.loads(line)
            prompt = msg["message"]["content"][0]["text"]
            if n == 1:
                print(json.dumps({"type": "system", "subtype": "init", "session_id": SESSION_ID}))
            self.turn(n, prompt)
            out = {"type": "result", "subtype": "success", "is_error": False, "num_turns": n}
            print(json.dumps({**out, "session_id": SESSION_ID}), flush=True)
        self.writer.close()
        return 0


def parser() -> argparse.ArgumentParser:
    h = argparse.ArgumentParser(prog="e2_pseudo_harness")
    h.add_argument("--proxy-record", required=True)
    h.add_argument("--model", required=True)
    h.add_argument("--rounds", type=int, required=True)
    h.add_argument("--placebo", default=None)
    h.add_argument("--name", action="append", default=[])
    for flag in (
        "--nsr-round",
        "--nsr-edit-keep-round",
        "--nsr-bash-round",
        "--placebo-round",
        "--harness-removal-round",
        "--remention-round",
        "--hang-round",
        "--exit-round",
    ):
        h.add_argument(flag, type=int, default=None)
    return h


def main(argv: Sequence[str] | None = None) -> int:
    return PseudoHarness(parser().parse_args(argv)).main()


if __name__ == "__main__":
    sys.exit(main())
