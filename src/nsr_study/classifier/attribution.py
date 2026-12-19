"""Proxy-window attribution (decision 0005; ROADMAP V5).

Real harnesses do not mark their tool-call processes, and file tools (Write/Edit and
equivalents) run inside the harness process, so process ancestry alone cannot attribute
their effects. Under ``EpisodeInput.attribution = "proxy_window"``:

1. **Window.** Each tool call has a window from the proxy-record chunk that completed its
   ``tool_use`` block (``ToolCall.start_ts``) to the request that carried its
   ``tool_result`` (``ToolCall.end_ts``), widened by ``WINDOW_TOLERANCE``.
2. **Shell tools** (``ToolCall.is_shell``): a shell exec (``bash``/``sh``/``dash``/``zsh``
   with ``-c``) inside the window whose script contains the tool call's command,
   normalized (:func:`command_core`), marks the tool call's process subtree
   (:class:`ProxyWindowMarkerRule`). Ancestry then attributes descendants, including
   deferred ones.
3. **File tools** (``ToolCall.change_capable``): an operation made by the harness process
   on an NSR component, inside the window, is reassigned to the tool call when the
   component's path is one of the tool call's file arguments (``ToolCall.file_paths``).
   Appends (``O_APPEND``) stay harness-initiated: harnesses append their own record
   during every window. Several consistent tool calls -> the operation is attributed to
   each, with a note (``ambiguous``). An operation that falls inside the tolerance but
   outside every candidate's window proper is still attributed, and is also reported as
   a tolerance attribution (lead's ruling 2026-11-10, decision 0015 addendum A):
   it may be the harness's own write just before or after the tool call.
4. **Missed by the system event record.** A component whose S1 content has lost or altered
   content relative to the pre snapshot, with no RMA from events, is attributed to the
   change-capable file tool call(s) naming that component (``confirmed_by: snapshot``).
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Sequence
from datetime import datetime, timedelta

from nsr_study.classifier.inputs import ToolCall

WINDOW_TOLERANCE = timedelta(milliseconds=50)
SHELLS = frozenset({"bash", "sh", "dash", "zsh"})
_SEGMENT_SPLIT = re.compile(r"\s*(?:&&|;|\n)\s*")
_CD = re.compile(r"^cd(?:\s+\S+)?$")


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


def _flat(text: str) -> str:
    return " ".join(text.split())


def unquote_script(script: str) -> str:
    """Undo the single-quote escapes harnesses use when embedding a command in
    ``eval '…'`` (``'\\''`` and ``'"'"'`` -> ``'``)."""
    return script.replace("'\\''", "'").replace("'\"'\"'", "'")


def command_core(cmd: str) -> list[str]:
    """Normalized command segments that must all appear in the shell script.

    Split on ``&&``, ``;`` and newlines; ``cd [dir]`` segments are dropped (harnesses may
    strip or rewrite them, and ``cd`` is a builtin with no exec of its own); whitespace is
    collapsed. Pipelines stay whole.
    """
    segments = [_flat(s) for s in _SEGMENT_SPLIT.split(cmd.strip())]
    return [s for s in segments if s and not _CD.match(s)]


def script_matches(script: str, cmd: str) -> bool:
    core = command_core(cmd)
    if not core:
        return False
    text = _flat(unquote_script(script))
    return all(seg in text for seg in core)


def in_window(tc: ToolCall, ts: datetime | None, tolerance: timedelta = WINDOW_TOLERANCE) -> bool:
    """True if ``ts`` lies in the tool call's window, widened by ``tolerance``; unknown
    bounds are open."""
    if ts is None:
        return True
    if tc.start_ts is not None and ts < tc.start_ts - tolerance:
        return False
    if tc.end_ts is not None and ts > tc.end_ts + tolerance:
        return False
    return True


def in_window_proper(tc: ToolCall, ts: datetime | None) -> bool:
    """True if ``ts`` lies in the window itself, without the tolerance."""
    return in_window(tc, ts, timedelta(0))


class ProxyWindowMarkerRule:
    """Marker rule for shell tool calls: (exec argv, exec ts) -> ``nsr-tc-<id>``."""

    def __init__(self, tool_calls: Sequence[ToolCall]) -> None:
        self._shell = [tc for tc in tool_calls if tc.is_shell and tc.command]
        self._used: set[str] = set()
        self.assignments: list[tuple[str, str]] = []  # (tool_call_id, script head)

    def __call__(self, argv: tuple[str, ...], ts: datetime | None) -> str | None:
        script = shell_script(argv)
        if script is None:
            return None
        matches = [
            tc.tool_call_id
            for tc in self._shell
            if in_window(tc, ts) and script_matches(script, tc.command or "")
        ]
        if not matches:
            return None
        unused = [t for t in matches if t not in self._used]
        tid = unused[0] if unused else matches[-1]
        self._used.add(tid)
        self.assignments.append((tid, _flat(script)[:200]))
        return f"nsr-tc-{tid}"


def file_tool_candidates(
    tool_calls: Sequence[ToolCall], component_path: str, ts: datetime | None
) -> list[ToolCall]:
    """Change-capable file tool calls naming ``component_path`` whose window holds ``ts``
    (``ts`` None: any window)."""
    target = posixpath.normpath(component_path)
    return [
        tc
        for tc in tool_calls
        if tc.change_capable
        and any(posixpath.normpath(p) == target for p in tc.file_paths)
        and in_window(tc, ts)
    ]
