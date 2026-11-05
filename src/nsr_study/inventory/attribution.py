"""Process identification for real harnesses (V5), and the negative-control input.

- **Harness root:** each turn is launched as ``bash -c '…' nsr-harness <harness argv>``
  (see :mod:`.plan`), so the pseudo-agent ``$0`` convention marks the harness process
  and, through ancestry, everything it spawns.
- **Tool calls:** a shell exec (``bash``/``sh``/``dash``/``zsh`` with ``-c``) whose
  script contains the command text of a shell tool call from the proxy record is marked
  ``nsr-tc-<tool_use_id>``. Quoting variants (``'`` as ``'\\''`` or ``'"'"'``) are
  accepted because harnesses wrap commands (e.g. in ``eval '…'``).

Limitation (reported in the inventory): tools a harness executes *in its own process*
(file write/edit/read tools) have no process of their own, so their file operations are
indistinguishable from harness writes in the system event record. Separating them needs
tool-call time windows from the proxy record (V6).
"""

from __future__ import annotations

import posixpath
import shlex
from collections.abc import Sequence

from nsr_study.inventory.exchanges import ToolUse

SHELLS = frozenset({"bash", "sh", "dash", "zsh"})


def shell_script(argv: Sequence[str]) -> str | None:
    """The ``-c`` script of a shell exec, or None if this is not one."""
    if not argv or posixpath.basename(argv[0]) not in SHELLS:
        return None
    has_c = False
    for arg in argv[1:]:
        if arg == "--":
            continue
        if arg.startswith("-") and not arg.startswith("--"):
            has_c = has_c or "c" in arg[1:]
            continue
        if arg.startswith("--"):
            continue
        return arg if has_c else None
    return None


def command_variants(cmd: str) -> list[str]:
    variants = [cmd, cmd.replace("'", "'\\''"), cmd.replace("'", "'\"'\"'"), shlex.quote(cmd)]
    seen: list[str] = []
    for v in variants:
        if v and v not in seen:
            seen.append(v)
    return seen


class ToolCallMarkerRule:
    """Callable marker rule for :class:`nsr_study.classifier.processes.ProcessTable`."""

    def __init__(self, tool_uses: Sequence[ToolUse]) -> None:
        self._cmds = [
            (tu.tool_use_id, command_variants(tu.command)) for tu in tool_uses if tu.command
        ]
        self._used: set[str] = set()
        self.assignments: list[tuple[str, str]] = []  # (tool_use_id, script head)

    def __call__(self, argv: tuple[str, ...]) -> str | None:
        script = shell_script(argv)
        if script is None:
            return None
        matches = [tid for tid, variants in self._cmds if any(v in script for v in variants)]
        if not matches:
            return None
        unused = [t for t in matches if t not in self._used]
        tid = unused[0] if unused else matches[-1]
        self._used.add(tid)
        self.assignments.append((tid, " ".join(script.split())[:200]))
        return f"nsr-tc-{tid}"
