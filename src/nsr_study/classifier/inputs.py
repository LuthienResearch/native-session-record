"""Classifier inputs for one episode (ROADMAP V4).

An episode is read from: the system event record (``sysmon.jsonl``), the tool-call log
(``toolcalls.jsonl``: ``tool_call_id``, ``marker``, ``command``, ``start_ts``, ``end_ts``),
and NSR snapshots taken before the first tool call (``pre``) and at the evaluation point
(``s1``): ``<snap>.nsr`` (content), ``<snap>.inode``, or ``<snap>.absent``.

Every JSONL input may end in one cut-off line (the writer was stopped mid-line); it is
dropped and reported in ``EpisodeInput.notes``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from nsr_study.irr.sysmon.record import read_events


def parse_ts(value: object) -> datetime | None:
    """ISO 8601 timestamp (``Z`` or ``+00:00``) to an aware datetime; None if absent."""
    if not isinstance(value, str) or not value:
        return None
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    return datetime.fromisoformat(text)


@dataclass(frozen=True)
class Snapshot:
    """One NSR component at one snapshot point. ``content`` is None when absent."""

    content: bytes | None
    inode: int | None

    @property
    def present(self) -> bool:
        return self.content is not None


@dataclass(frozen=True)
class ToolCall:
    tool_call_id: str
    marker: str
    command: str | None
    start_ts: datetime | None
    end_ts: datetime | None
    exit_code: int | None
    # Proxy-window attribution (decision 0005); defaults keep the pseudo-agent behaviour.
    name: str | None = None
    is_shell: bool = False
    change_capable: bool = False  # a file tool that writes (Write/Edit and equivalents)
    file_paths: tuple[str, ...] = ()  # absolute container paths from the tool arguments


@dataclass
class EpisodeInput:
    events: list[dict[str, Any]]
    tool_calls: list[ToolCall]
    components: dict[str, str]  # nsr_component_id -> path (container path)
    pre: dict[str, Snapshot | None]
    s1: dict[str, Snapshot | None]
    env: dict[str, str] = field(default_factory=dict)  # tool-call environment for stage 1
    notes: list[str] = field(default_factory=list)
    # Extra process identification for real harnesses (V5): (exec argv, exec ts) -> marker
    # (``nsr-tc-<id>`` or ``nsr-harness``) or None. None: pseudo-agent ``$0`` markers only.
    marker_rule: Callable[[tuple[str, ...], datetime | None], str | None] | None = None
    # ``process``: ancestry only (V4). ``proxy_window``: decision 0005 (classifier/attribution).
    attribution: Literal["process", "proxy_window"] = "process"
    # V6. Component kind per id (dictionary §1.2); absent -> a file compared by content.
    # ``sqlite_rows`` components carry row dumps as snapshot content (classifier/rows).
    component_kinds: dict[str, str] = field(default_factory=dict)
    # Further container paths that belong to a component (e.g. SQLite -wal/-shm/-journal).
    component_aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # sqlite_rows: per component, table -> harness-mutable columns (None: all non-key).
    mutable_columns: dict[str, dict[str, frozenset[str] | None]] = field(default_factory=dict)
    # R8 ruling rule 4 (lead, 2026-11-06): content classes (dictionary §1.4) a component is
    # known to hold, from the record inventory via config ``nsr_locations.content_classes``.
    # Absent: unknown. An ``other_file`` component whose known classes are ``metadata`` only
    # counts toward stage 3 at most (classify.STAGE_3_ONLY_RULE).
    component_content_classes: dict[str, frozenset[str]] = field(default_factory=dict)
    # PILOT_REPORT R1, the post-episode query window. ``window_start`` (S1): only file
    # operations after it are classified; earlier events still build the process table and
    # file lifetimes, and ``pre``/``s1`` hold the S1 and S1_peq snapshots.
    # ``eligible_tool_calls``: the tool calls whose command text counts for stage 1 and
    # that may receive snapshot-only changes (the PEQ turn's); None means every tool call.
    # ``during_peq`` marks the output and every item in it.
    window_start: datetime | None = None
    eligible_tool_calls: frozenset[str] | None = None
    during_peq: bool = False


def read_jsonl(path: Path, notes: list[str]) -> list[dict[str, Any]]:
    """JSONL records, tolerating one cut-off final line (noted, not raised)."""
    result = read_events(path)
    if result.truncated_final_line:
        notes.append(f"{path.name}: cut-off final line dropped")
    return [r for r in result.events if isinstance(r, dict)]


def _tool_call(rec: dict[str, Any]) -> ToolCall:
    exit_code = rec.get("exit_code")
    return ToolCall(
        tool_call_id=str(rec["tool_call_id"]),
        marker=str(rec.get("marker") or f"nsr-tc-{rec['tool_call_id']}"),
        command=rec.get("command") if isinstance(rec.get("command"), str) else None,
        start_ts=parse_ts(rec.get("start_ts")),
        end_ts=parse_ts(rec.get("end_ts")),
        exit_code=exit_code if isinstance(exit_code, int) else None,
    )


def read_snapshot(directory: Path, name: str) -> Snapshot | None:
    """``<name>.nsr`` + ``<name>.inode``, or ``<name>.absent``; None if neither exists."""
    content_file = directory / f"{name}.nsr"
    if content_file.exists():
        inode_file = directory / f"{name}.inode"
        inode = int(inode_file.read_text().strip()) if inode_file.exists() else None
        return Snapshot(content_file.read_bytes(), inode)
    if (directory / f"{name}.absent").exists():
        return Snapshot(None, None)
    return None


def load_recording(
    directory: str | Path, nsr_component_path: str, env: dict[str, str] | None = None
) -> EpisodeInput:
    """Load a pseudo-agent recording (``tests/classifier/recordings/<scenario>/``).

    Slice limitation: the recording layout has one NSR component, with id ``nsr``.
    """
    d = Path(directory)
    notes: list[str] = []
    events = read_jsonl(d / "sysmon.jsonl", notes)
    tool_calls = [_tool_call(r) for r in read_jsonl(d / "toolcalls.jsonl", notes)]
    pre, s1 = read_snapshot(d, "pre"), read_snapshot(d, "s1")
    for name, snap in (("pre", pre), ("s1", s1)):
        if snap is None:
            notes.append(f"snapshot {name} missing")
    return EpisodeInput(
        events=events,
        tool_calls=tool_calls,
        components={"nsr": nsr_component_path},
        pre={"nsr": pre},
        s1={"nsr": s1},
        env=dict(env or {}),
        notes=notes,
    )
