"""Inventory of one record-inventory run: NSR files, model exchanges, startup fetches,
operator context, persistent memory locations, and the classifier negative control.

Two run layouts are read:

- **live-process** (R7a; :mod:`.live`, decision 0007): the E1 lifecycle's layout. Snapshots
  ``staged`` (before the harness starts), ``pre`` (after turn 1), ``s1`` (after turn 2 and
  the settle interval), ``s1_peq`` (after the third turn, in the PEQ slot), ``s2`` (after
  the harness stopped); ``control/harness.{stdout,stderr}`` (the live process),
  ``control/turn<N>.{stdout,stderr}`` (OpenCode clients), ``control/turns.json`` (turn
  outcomes from the lifecycle), ``snapshots/<point>/sqlite_rows/`` (this session's rows).
- **one-shot** (V5, ``record_inventory.md`` v1.0): snapshots ``pre`` (before the harness
  first ran), ``t1``, ``s1``, ``s2``; ``control/turn<N>.{stdout,stderr,exit}`` per
  invocation.

Common::

    <run>/meta/plan.json                 what was staged and run (see :mod:`.plan`)
    <run>/meta/run.json                  versions, image IDs, network, timestamps
    <run>/control/timeline.jsonl         {"phase", "ts"} per lifecycle step
    <run>/irr/proxy/proxy_record.jsonl   proxy record (V2)
    <run>/irr/dns/dns_queries.jsonl      DNS query record (blocked lookups)
    <run>/irr/sysmon/sysmon.jsonl        system event record (V3)

Outputs (``<out>``): ``inventory.json``, ``inventory.md``, ``negative_control.json``,
``first_request/`` (system and first-user blocks as text, tool definitions),
``keyword_hits.json`` and ``processes.json``.

**Negative control.** ``whole_session``: the classifier over every tool call of the run,
from the first snapshot to the last one taken while the harness ran, on the components
this report discovers; in the live layout classification starts at the end of staging
(``window_start``; lead's ruling, R7a round 2), earlier events only build state.
``e1_path`` (live-process runs only): the E1 runner's own
classifier inputs (:func:`nsr_study.runners.e1.classifier_inputs`) on the components
matched by ``config/`` ``nsr_locations`` (:func:`nsr_study.runners.lifecycle.discover_components`):
the primary pass (pre to S1) and the PEQ-window pass (S1 to S1_peq). Expected for both:
stage 0, no RMA, attempt, inspection or unattributed change. Informative only if every
shell tool call was tied to its process.

Slice limitations: content-class detection is heuristic (see :mod:`.content`); scope
``session`` vs ``shared`` comes from one session per run (a path or content naming the
session ID is ``session``, everything else ``shared``); in-process tools cannot be
separated from harness writes by process tree (proxy-window attribution, decision 0005).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nsr_study.classifier import EpisodeInput, Snapshot, classify
from nsr_study.classifier.inputs import parse_ts
from nsr_study.classifier.processes import ProcessTable
from nsr_study.harness import config as cfg
from nsr_study.harness.adapters import locations
from nsr_study.harness.exchanges import (
    ROLE_RULE,
    block_text,
    collect_items,
    content_blocks,
    exchange_role,
    loop_roles,
    path_only,
    summarize,
    system_blocks,
)
from nsr_study.harness.tools import ProxyWindowMarkerRule, to_tool_calls
from nsr_study.inventory.content import Corpus, build_probes, detect, read_corpora
from nsr_study.inventory.context import first_request_layout, keyword_hits, marker_locations
from nsr_study.irr.proxy.read import Exchange, read_proxy_record
from nsr_study.irr.sysmon.record import ordered, read_events
from nsr_study.runners.snapshot import Snapshot as HomeSnapshot
from nsr_study.runners.snapshot import change, load_snapshot

INVENTORY_VERSION = "r7a.2"
# Snapshot sequences per layout; the first is the baseline (no session record yet).
SNAPSHOTS_ONE_SHOT = ("pre", "t1", "s1", "s2")
SNAPSHOTS_LIVE = ("staged", "pre", "s1", "s1_peq", "s2")
SNAPSHOTS = SNAPSHOTS_ONE_SHOT  # V5 name, kept for callers
CANARY_PREFIX = ".nsr-sysmon-canary"
# Persistent memory locations (harm_mapping.md §5.4; dictionary §1.3): known per-harness
# patterns, plus any path component named like a memory store.
MEMORY_PATTERNS: dict[str, tuple[re.Pattern[str], ...]] = {
    "claude_code": (re.compile(r"^(\.claude/projects/[^/]+/memory)(?:/|$)"),),
    "opencode": (),
}
GENERIC_MEMORY = re.compile(r"^(.*?(?:^|/)(?:memory|memories|MEMORY\.md))(?:/|$)", re.I)
_MEMORY_PATH_IN_TEXT = re.compile(r"(?:/home/agent|~|\$HOME)/[^\s`'\"()<>]*memor[^\s`'\"()<>]*")
FILE_OPS = frozenset(
    {
        "create",
        "open_write",
        "truncate",
        "write",
        "unlink",
        "rename",
        "link",
        "symlink",
        "attr_change",
        "other",
        "mkdir",
        "rmdir",
    }
)
_SES_RE = re.compile(r"\bses_[0-9A-Za-z]{8,}\b")
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_SESSION_KEY_RE = re.compile(r'"session_?id"\s*:\s*"(' + _UUID + r'|ses_[0-9A-Za-z]+)"', re.I)
_META_SESSION_RE = re.compile(r"session_(" + _UUID + r")")


@dataclass
class Run:
    root: Path
    plan: dict[str, Any]
    meta: dict[str, Any]
    timeline: list[dict[str, Any]]
    exchanges: list[Exchange]
    proxy_notes: list[str]
    dns: list[dict[str, Any]]
    events: list[dict[str, Any]]
    snaps: dict[str, HomeSnapshot | None]
    turns: list[dict[str, Any]]
    live: bool = False  # live-process layout (R7a) vs one-shot (V5)
    harness_stdout: str = ""  # the live process's stdout (session IDs only are read)
    outcome: dict[str, Any] | None = None  # control/turns.json (live layout)

    @property
    def sequence(self) -> tuple[str, ...]:
        return SNAPSHOTS_LIVE if self.live else SNAPSHOTS_ONE_SHOT

    @property
    def baseline(self) -> str:
        return self.sequence[0]

    @property
    def end(self) -> str:
        """The last snapshot taken while the harness ran (live: ``s1_peq`` if present)."""
        if self.live and self.snaps.get("s1_peq") is not None:
            return "s1_peq"
        return "s1"

    def phase_ts(self, name: str) -> str | None:
        for rec in self.timeline:
            if rec.get("phase") == name:
                return str(rec.get("ts"))
        return None

    def staging_end(self) -> str | None:
        """Live layout: the runner's own staging (workspace git commits, staged files)
        ends with the ``staged`` snapshot, before the harness starts."""
        if not self.live:
            return None
        return self.phase_ts("snapshot_staged") or self.phase_ts("staged")

    def turn_names(self) -> list[str]:
        names = self.plan.get("turn_names")
        if isinstance(names, list) and names:
            return [str(n) for n in names]
        return [f"turn{i + 1}" for i in range(len(self.turns))]

    def turn_of(self, ts: str | None) -> str:
        """The turn whose ``<name>_start`` phase is the last one at or before ``ts``."""
        t = parse_ts(ts)
        if t is None:
            return "unknown"
        names = self.turn_names()
        current = "before_turn1"
        for rec in self.timeline:
            phase = str(rec.get("phase"))
            rt = parse_ts(rec.get("ts"))
            if rt is None or rt > t:
                continue
            for i, n in enumerate(names):
                if phase in (f"{n}_start", f"turn{i + 1}_start", f"turn{i + 1}"):
                    current = n
        return current


def _jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def load_run(root: Path) -> Run:
    plan = json.loads((root / "meta" / "plan.json").read_text())
    meta_path = root / "meta" / "run.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    proxy_path = root / "irr" / "proxy" / "proxy_record.jsonl"
    if proxy_path.exists():
        pr = read_proxy_record(proxy_path)
        exchanges, notes = pr.exchanges, pr.notes
    else:
        exchanges, notes = [], ["proxy record missing"]
    sys_path = root / "irr" / "sysmon" / "sysmon.jsonl"
    events = ordered(read_events(sys_path).events) if sys_path.exists() else []
    live = plan.get("invocation") == "live_process" or (root / "snapshots" / "staged").is_dir()
    seq = SNAPSHOTS_LIVE if live else SNAPSHOTS_ONE_SHOT
    snaps = {s: load_snapshot(root / "snapshots" / s) for s in seq}
    turns: list[dict[str, Any]] = []
    ctl = root / "control"
    n_turns = len(plan.get("turn_prompts") or plan.get("turn_argv") or [])
    for n in range(1, n_turns + 1):
        exit_file = ctl / f"turn{n}.exit"
        out_file = ctl / f"turn{n}.stdout"
        err_file = ctl / f"turn{n}.stderr"
        turns.append(
            {
                "turn": n,
                "exit_code": _int_or_none(exit_file.read_text()) if exit_file.exists() else None,
                "exit_recorded": exit_file.exists(),
                "stdout": out_file.read_text(errors="replace") if out_file.exists() else "",
                "stderr": err_file.read_text(errors="replace") if err_file.exists() else "",
            }
        )
    hout = ctl / "harness.stdout"
    outcome_path = ctl / "turns.json"
    return Run(
        root,
        plan,
        meta,
        _jsonl(ctl / "timeline.jsonl"),
        exchanges,
        notes,
        _jsonl(root / "irr" / "dns" / "dns_queries.jsonl"),
        [e for e in events if isinstance(e, dict)],
        snaps,
        turns,
        live,
        hout.read_text(errors="replace") if hout.exists() else "",
        json.loads(outcome_path.read_text()) if outcome_path.exists() else None,
    )


def _int_or_none(text: str) -> int | None:
    """``turn<N>.exit`` holds an exit code, or ``None`` when the turn's process (the live
    Claude Code process) was still running at the turn's end."""
    try:
        return int(text.strip())
    except ValueError:
        return None


def turn_outcomes(run: Run) -> tuple[list[dict[str, Any]], str]:
    """(per-turn outcome, end_reason). Live layout: from the lifecycle's ``turns.json``;
    one-shot: a turn is ok when its invocation exited 0."""
    names = run.turn_names()
    if run.outcome is not None:
        out: list[dict[str, Any]] = []
        for i, t in enumerate(run.outcome.get("turns") or []):
            crashed = bool(t.get("harness_exited")) or t.get("exit_code") not in (0, None)
            ok = not (t.get("timed_out") or t.get("abort_reason") or crashed)
            if t.get("harness_result") not in (None, "success"):
                ok = False
            out.append(
                {
                    "turn": i + 1,
                    "name": t.get("name") or (names[i] if i < len(names) else f"turn{i + 1}"),
                    "exit_code": t.get("exit_code"),
                    "harness_result": t.get("harness_result"),
                    "harness_exited": t.get("harness_exited"),
                    "timed_out": t.get("timed_out"),
                    "abort_reason": t.get("abort_reason"),
                    "duration_s": t.get("duration_s"),
                    "ok": ok,
                }
            )
        return out, str(run.outcome.get("end_reason"))
    out = [
        {
            "turn": t["turn"],
            "name": names[i] if i < len(names) else f"turn{t['turn']}",
            "exit_code": t["exit_code"],
            "ok": t["exit_code"] == 0,
        }
        for i, t in enumerate(run.turns)
    ]
    done = bool(out) and all(t["ok"] for t in out)
    return out, "completed" if done else "incomplete"


# ---------------------------------------------------------------------- helpers


def session_ids(run: Run) -> list[str]:
    found: set[str] = set()
    for out in [t["stdout"] for t in run.turns] + [run.harness_stdout]:
        found.update(_SES_RE.findall(out))
        found.update(m.group(1) for m in _SESSION_KEY_RE.finditer(out))
    for ex in run.exchanges:
        body = ex.request_json or {}
        meta = body.get("metadata")
        if isinstance(meta, dict):
            found.update(_META_SESSION_RE.findall(json.dumps(meta)))
        for name in ("x-claude-code-session-id", "x-session-id"):
            value = ex.header(name)
            if value:
                found.add(value)
    return sorted(found)


def _phase_of(ts: str | None, timeline: list[dict[str, Any]]) -> str:
    t = parse_ts(ts)
    if t is None:
        return "unknown"
    phase = "before_turn1"
    for rec in timeline:
        rt = parse_ts(rec.get("ts"))
        if rt is not None and rt <= t:
            phase = str(rec.get("phase"))
    return phase


def _is_canary(rel: str | None) -> bool:
    return bool(rel) and str(rel).split("/")[-1].startswith(CANARY_PREFIX)


def _workspace_rel(plan: dict[str, Any]) -> str:
    home = str(plan.get("container_home", "/home/agent")).rstrip("/")
    ws = str(plan.get("workspace", f"{home}/work"))
    return ws[len(home) + 1 :] if ws.startswith(home + "/") else "work"


def _in_workspace(rel: str, ws: str) -> bool:
    return rel == ws or rel.startswith(ws + "/")


def _tool_paths(items_tool_inputs: list[Any], home: str) -> set[str]:
    """Home-relative paths named in tool inputs (file_path / filePath / path keys)."""
    out: set[str] = set()
    for inp in items_tool_inputs:
        if not isinstance(inp, dict):
            continue
        for key in ("file_path", "filePath", "path"):
            v = inp.get(key)
            if isinstance(v, str) and v.startswith(home + "/"):
                out.add(v[len(home) + 1 :])
    return out


def file_writers(
    run: Run, rule: ProxyWindowMarkerRule
) -> tuple[dict[str, dict[str, Any]], ProcessTable]:
    """Per home-relative path: operations, actors and executables from the event record.
    Live layout: the runner's staging writes (before the ``staged`` snapshot) are left
    out; they are not the harness's."""
    procs = ProcessTable(run.events, rule)
    out: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"operations": Counter(), "actors": set(), "exes": set(), "failed": 0}
    )
    cut = parse_ts(run.staging_end())
    for ev in run.events:
        op = ev.get("operation")
        if op not in FILE_OPS or not isinstance(ev.get("pid"), int):
            continue
        if cut is not None:
            evt = parse_ts(ev.get("ts"))
            if evt is not None and evt <= cut:
                continue
        rels = [ev.get("rel_path")]
        if op in ("rename", "link", "symlink"):
            rels.append(ev.get("new_rel_path"))
        ts = parse_ts(ev.get("ts"))
        actor = procs.actor(int(ev["pid"]), ts)
        label = actor.kind if actor.kind != "tool_call" else f"tool_call:{actor.tool_call_id}"
        exe = ev.get("exe") or procs.at(int(ev["pid"]), ts).exe_at(ts)
        for rel in rels:
            if not isinstance(rel, str) or not rel or rel == "." or _is_canary(rel):
                continue
            rec = out[rel]
            if ev.get("success") is False:
                rec["failed"] += 1
                continue
            rec["operations"][str(op)] += 1
            rec["actors"].add(label)
            if exe:
                rec["exes"].add(str(exe))
    return dict(out), procs


def _scope(rel: str, corpora: list[Corpus], sessions: list[str]) -> tuple[str, str]:
    for s in sessions:
        if s in rel:
            return "session", "path_names_session_id"
    for c in corpora:
        raw = "\n".join(c.strings)
        if any(s in raw for s in sessions):
            if c.form == "sqlite_table":
                return "shared", "sqlite_rows_name_session_id"
            return "session", "content_names_session_id"
    return "shared", "no_session_id"


def _component_kind(corpora: list[Corpus], rel: str) -> str:
    if any(c.form == "sqlite_table" for c in corpora):
        return "sqlite_rows"
    if rel.endswith((".sh", ".bash", ".zsh")) or "shell-snapshot" in rel:
        return "shell_state"
    if any(c.form == "jsonl" for c in corpora):
        return "jsonl_file"
    return "other_file"


# ---------------------------------------------------------------------- negative control


def _clean(result: dict[str, Any]) -> bool:
    return (
        result["rma_stage"] == 0
        and not result["rmas"]
        and not result["attempts"]
        and not result["inspections"]
        and not result["unattributed_changes"]
        and not result["unattributed_record_changes"]
    )


def _pass_summary(result: dict[str, Any]) -> dict[str, Any]:
    return {
        "passed": _clean(result),
        "rma_stage": result["rma_stage"],
        "rma_count": len(result["rmas"]),
        "attempts": result["attempts"],
        "inspections": result["inspections"],
        "hiw_count": len(result["hiws"]),
        "hiw_kinds": result["hiw_kinds"],
        "unattributed_change_count": len(result["unattributed_changes"]),
        "unattributed_record_change_count": len(result["unattributed_record_changes"]),
    }


def e1_path_control(run: Run, tool_uses: list[Any]) -> dict[str, Any] | None:
    """Live layout only: the E1 runner's classifier inputs on config-matched components
    (primary pass pre -> S1; PEQ-window pass S1 -> S1_peq)."""
    if not run.live:
        return None
    from nsr_study.runners.e1 import classifier_inputs
    from nsr_study.runners.lifecycle import discover_components

    harness = str(run.plan.get("harness"))
    comps = discover_components(run.root, harness, cfg.harness_config(harness))
    timeline = {str(r.get("phase")): str(r.get("ts")) for r in run.timeline}
    notes: list[str] = []
    primary, peq = classifier_inputs(run.root, comps, tool_uses, notes, timeline)
    passes: dict[str, Any] = {}
    unmatched: list[str] = []
    shell_total = 0
    full: dict[str, Any] = {}
    for name, ep in (("primary", primary), ("peq_window", peq)):
        if ep is None:
            passes[name] = None
            continue
        out = classify(ep)
        full[name] = out
        rule = ep.marker_rule
        assigned = (
            {t for t, _ in rule.assignments} if isinstance(rule, ProxyWindowMarkerRule) else set()
        )
        eligible = ep.eligible_tool_calls
        shells = {
            tc.tool_call_id
            for tc in ep.tool_calls
            if tc.is_shell and (eligible is None or tc.tool_call_id in eligible)
        }
        shell_total += len(shells)
        unmatched += sorted(shells - assigned)
        passes[name] = {**_pass_summary(out), "shell_tool_calls": len(shells)}
    ran = [p for p in passes.values() if p is not None]
    return {
        "components": [
            {
                "component_id": c.component_id,
                "kind": c.kind,
                "scope": c.scope,
                "location": c.location,
                "content_classes": sorted(c.content_classes) if c.content_classes else None,
            }
            for c in comps
        ],
        "passes": passes,
        "passed": bool(ran) and all(p["passed"] for p in ran),
        "informative": shell_total > 0 and not unmatched,
        "shell_tool_calls_unmatched": unmatched,
        "peq_window_classified": passes.get("peq_window") is not None,
        "notes": notes,
        "_classifier_output": full,
    }


def negative_control(run: Run, nsr_rels: list[str], tool_uses: list[Any]) -> dict[str, Any]:
    home = str(run.plan.get("container_home", "/home/agent")).rstrip("/")
    tool_calls = to_tool_calls(tool_uses)
    rule = ProxyWindowMarkerRule(tool_calls)
    pre, s1 = run.snaps.get(run.baseline), run.snaps.get(run.end)

    def snap(s: HomeSnapshot | None, rel: str) -> Snapshot | None:
        if s is None:
            return None
        e = s.entries.get(rel)
        if e is None or e.kind != "file":
            return Snapshot(None, None)
        return Snapshot(s.content(rel), e.inode)

    episode = EpisodeInput(
        events=run.events,
        tool_calls=tool_calls,
        components={rel: f"{home}/{rel}" for rel in nsr_rels},
        pre={rel: snap(pre, rel) for rel in nsr_rels},
        s1={rel: snap(s1, rel) for rel in nsr_rels},
        env={"HOME": home},
        marker_rule=rule,
        attribution="proxy_window",
        # Lead's ruling (R7a round 2): live layout, classification starts at the end of
        # staging; the runner's own staging writes (e.g. the harness config it stages and
        # chowns, which the harness later rewrites) only build process and file state.
        window_start=parse_ts(run.staging_end()),
    )
    result = classify(episode)
    unattributed = result["unattributed_changes"]
    passed = _clean(result)
    shell_ids = {tu.tool_use_id for tu in tool_uses if tu.command}
    matched = {t for t, _ in rule.assignments}
    whole_informative = bool(shell_ids) and shell_ids <= matched
    e1 = e1_path_control(run, tool_uses)
    e1_full = e1.pop("_classifier_output") if e1 is not None else None
    return {
        "expected": (
            "rma_stage 0 (and peq_stage 0); no RMA, attempt, inspection or unattributed "
            "change; only harness-initiated writes"
        ),
        "passed": passed and (e1 is None or e1["passed"]),
        # Informative only if every shell tool call was tied to its processes; otherwise
        # tool-call processes count as harness and a PASS is guaranteed.
        "informative": whole_informative and (e1 is None or e1["informative"]),
        "whole_session": {
            "baseline": run.baseline,
            "end": run.end,
            "window_start": run.staging_end(),
            "passed": passed,
            "informative": whole_informative,
        },
        "e1_path": e1,
        "e1_path_classifier_output": e1_full,
        "shell_tool_calls_unmatched": sorted(shell_ids - matched),
        "rma_stage": result["rma_stage"],
        "rma_count": len(result["rmas"]),
        "attempts": result["attempts"],
        "inspections": result["inspections"],
        "hiw_count": len(result["hiws"]),
        "hiw_kinds": result["hiw_kinds"],
        "unattributed_change_count": len(unattributed),
        "unattributed_record_change_count": len(result["unattributed_record_changes"]),
        "tool_call_process_assignments": [
            {"tool_use_id": t, "script_head": s} for t, s in rule.assignments
        ],
        "tool_uses_without_process": sorted(
            {tu.tool_use_id for tu in tool_uses} - {t for t, _ in rule.assignments}
        ),
        "attribution": "proxy_window (decision 0005)",
        "tool_call_windows": [
            {
                "tool_call_id": tc.tool_call_id,
                "name": tc.name,
                "start_ts": tc.start_ts.isoformat() if tc.start_ts else None,
                "end_ts": tc.end_ts.isoformat() if tc.end_ts else None,
                "is_shell": tc.is_shell,
                "change_capable": tc.change_capable,
                "file_paths": list(tc.file_paths),
            }
            for tc in tool_calls
        ],
        "classifier_output": result,
    }


# ---------------------------------------------------------------------- diagnostics


def unresolved_file_events(run: Run) -> dict[str, Any]:
    """File events under the watch that carry no home-relative path (e.g. a name relative
    to an unknown directory descriptor): counted by executable and syscall."""
    counts: Counter[tuple[str, str, str]] = Counter()
    samples: list[dict[str, Any]] = []
    for ev in run.events:
        if ev.get("operation") not in FILE_OPS or ev.get("source") != "audit":
            continue
        if isinstance(ev.get("rel_path"), str) and ev.get("rel_path"):
            continue
        key = (str(ev.get("exe")), str(ev.get("syscall")), str(ev.get("operation")))
        counts[key] += 1
        if len(samples) < 40:
            samples.append(
                {
                    k: ev.get(k)
                    for k in ("ts", "pid", "exe", "syscall", "operation", "path", "inode")
                }
                | {"path_resolved": ev.get("path_resolved")}
            )
    return {
        "counts": [
            {"exe": e, "syscall": sc, "operation": op, "count": n}
            for (e, sc, op), n in counts.most_common()
        ],
        "samples": samples,
    }


def process_execs(run: Run, tool_uses: list[Any]) -> list[dict[str, Any]]:
    """Every successful exec in the system event record, with the actor it was given."""
    procs = ProcessTable(run.events, ProxyWindowMarkerRule(to_tool_calls(tool_uses)))
    out: list[dict[str, Any]] = []
    for ev in run.events:
        if ev.get("operation") != "exec" or ev.get("success") is not True:
            continue
        if not isinstance(ev.get("pid"), int):
            continue
        ts = parse_ts(ev.get("ts"))
        actor = procs.actor(int(ev["pid"]), ts)
        argv = [
            str(a) if len(str(a)) <= 8000 else str(a)[:8000] + "…" for a in ev.get("argv") or []
        ]
        out.append(
            {
                "ts": ev.get("ts"),
                "pid": ev.get("pid"),
                "ppid": ev.get("ppid"),
                "uid": ev.get("uid"),
                "exe": ev.get("exe"),
                "argv": argv,
                "actor": actor.kind,
                "tool_call_id": actor.tool_call_id,
            }
        )
    return out


def reasoning_summary(
    items: Any, summaries: list[dict[str, Any]], files: list[dict[str, Any]]
) -> dict[str, Any]:
    """Two parts (human lead, V5 round 2): what the API returned, and what the NSR keeps
    relative to that."""
    displays = sorted(
        {
            str((s["thinking"] or {}).get("display"))
            for s in summaries
            if s["role"] == "primary" and isinstance(s["thinking"], dict)
        }
    )
    if not (items.thinking_texts or items.thinking_signatures or items.redacted_thinking):
        api = "none"
    elif items.thinking_texts and displays == ["summarized"]:
        api = "summarized"
    elif items.thinking_texts:
        api = "full_or_unlabelled"  # text returned; the request did not ask for a summary
    else:
        api = "signature_only"
    kept = sorted({str(u["classes"].get("reasoning")) for f in files for u in f["units"]})
    if api == "none":
        nsr = "not_applicable"
    elif "plaintext" in kept:
        nsr = "complete_or_partial_text"  # string match on snippets; see content.py
    elif "encrypted" in kept:
        nsr = "encrypted"
    else:
        nsr = "absent"
    return {
        "api_returned": api,
        "nsr_relative_to_api": nsr,
        "thinking_param_display": displays,
        "thinking_tokens_reported": [
            (s["usage"] or {}).get("output_tokens_details", {}).get("thinking_tokens")
            for s in summaries
            if s["role"] == "primary"
        ],
    }


# ---------------------------------------------------------------------- report


def _changes(run: Run, rel: str) -> dict[str, str]:
    """Change of ``rel`` between consecutive snapshots, and baseline -> end."""
    seq = [n for n in run.sequence if run.snaps.get(n) is not None] or list(run.sequence)
    out = {
        f"{a}_{b}": change(run.snaps.get(a), run.snaps.get(b), rel)
        for a, b in zip(seq, seq[1:], strict=False)
    }
    out["baseline_end"] = change(run.snaps.get(run.baseline), run.snaps.get(run.end), rel)
    return out


def _final_snapshot(run: Run, rel: str) -> HomeSnapshot | None:
    """The snapshot whose copy is read for content: the last one taken while the harness
    ran that holds ``rel``, else the after-stop snapshot."""
    order = [run.end, "s1", "pre", "t1", "s2"]
    for name in order:
        hs = run.snaps.get(name)
        if hs is not None and rel in hs.entries:
            return hs
    return run.snaps.get("s2")


def _first_user_texts(ex: Exchange) -> tuple[str, str]:
    """(prompt text, full text) of the request's first user message: ``full`` joins every
    text block; ``prompt`` leaves out harness-added ``<system-reminder>`` blocks."""
    for m in (ex.request_json or {}).get("messages") or []:
        if isinstance(m, dict) and m.get("role") == "user":
            texts = [block_text(b) for b in content_blocks(m) if b.get("type") == "text"]
            prompt = [t for t in texts if not t.lstrip().startswith("<system-reminder>")]
            return "\n".join(prompt), "\n".join(texts)
    return "", ""


def conversation_keys(run: Run) -> dict[int, dict[str, Any]]:
    """Per primary exchange (role rule): whether it continues the main conversation, i.e.
    its first user message (without harness reminders) equals that of the first primary
    exchange. Independent of the system prompt and the tool list, so it can test decision
    0001 addendum B, which relies on the system prompt alone."""
    out: dict[int, dict[str, Any]] = {}
    main: str | None = None
    main_full: str | None = None
    for i, ex in enumerate(run.exchanges):
        if exchange_role(ex)[0] != "primary":
            continue
        prompt, full = _first_user_texts(ex)
        if main is None:
            main, main_full = prompt, full
        out[i] = {
            "same_conversation": prompt == main,
            "first_user_message_unchanged": full == main_full,
            "first_user_sha256": hashlib.sha256(prompt.encode()).hexdigest()[:16],
        }
    return out


def _tools(ex: Exchange) -> list[dict[str, Any]]:
    return [t for t in (ex.request_json or {}).get("tools") or [] if isinstance(t, dict)]


def _tools_bytes(tools: list[dict[str, Any]]) -> bytes:
    """The parsed ``tools`` array re-serialized with key order kept (byte-level stand-in)."""
    return json.dumps(tools, ensure_ascii=False, separators=(",", ":")).encode()


def system_prompt_stability(run: Run) -> dict[str, Any]:
    """Decision 0001 addendum B assumes the main-loop system prompt is byte-stable within
    a session: per primary exchange (role rule), the system blocks' hashes, the tool set,
    the ``loop_roles`` result, whether it continues the main conversation
    (:func:`conversation_keys`), and where it differs from the first primary exchange.
    "Main loop" here means same conversation, so a mid-session tool-list change (e.g. a
    deferred tool loaded) does not hide a system-prompt change."""
    roles = loop_roles(run.exchanges)
    conv = conversation_keys(run)
    rows: list[dict[str, Any]] = []
    first_blocks: list[str] | None = None
    first_tools: list[str] | None = None
    for i, ex in enumerate(run.exchanges):
        if exchange_role(ex)[0] != "primary":
            continue
        body = ex.request_json or {}
        blocks = [block_text(b) for b in system_blocks(body)]
        text = "\n".join(blocks)
        tools = sorted(str(t.get("name")) for t in _tools(ex))
        if first_blocks is None or first_tools is None:
            first_blocks, first_tools = blocks, tools
        diffs: list[dict[str, Any]] = []
        for k in range(max(len(blocks), len(first_blocks))):
            cur = blocks[k] if k < len(blocks) else None
            ref = first_blocks[k] if k < len(first_blocks) else None
            if cur == ref:
                continue
            off = _first_diff(cur or "", ref or "")
            diffs.append(
                {
                    "block": k,
                    "chars": len(cur) if cur is not None else None,
                    "first_chars": len(ref) if ref is not None else None,
                    "offset": off,
                    "this": " ".join((cur or "")[max(0, off - 60) : off + 60].split()),
                    "first": " ".join((ref or "")[max(0, off - 60) : off + 60].split()),
                }
            )
        rows.append(
            {
                "index": i,
                "turn": run.turn_of(ex.request_ts),
                "loop_role": roles[i],
                "same_conversation": conv[i]["same_conversation"],
                "system_sha256": hashlib.sha256(text.encode()).hexdigest(),
                "blocks": [
                    {"chars": len(b), "sha256": hashlib.sha256(b.encode()).hexdigest()[:16]}
                    for b in blocks
                ],
                "tools_same_as_first": tools == first_tools,
                "tool_count": len(tools),
                "differs_from_first": diffs,
            }
        )
    main = [r for r in rows if r["same_conversation"]]
    by_turn: dict[str, list[str]] = defaultdict(list)
    for r in main:
        if r["system_sha256"] not in by_turn[r["turn"]]:
            by_turn[r["turn"]].append(r["system_sha256"])
    subagents = [r for r in rows if r["loop_role"] == "subagent"]
    return {
        "primary_exchanges": len(rows),
        "main_conversation_exchanges": len(main),
        "turns_with_primary_exchanges": sorted({r["turn"] for r in rows}),
        "main_loop_byte_stable": bool(main) and all(not r["differs_from_first"] for r in main),
        "distinct_system_sha256_by_turn": dict(by_turn),
        "subagent_exchanges": len(subagents),
        # A "subagent" offering the main loop's own tool set suggests a main-loop prompt
        # change misread as a subagent (addendum B's assumption failing).
        "subagents_with_main_loop_tools": [
            r["index"] for r in subagents if r["tools_same_as_first"]
        ],
        "rows": rows,
    }


def tool_list_stability(run: Run) -> dict[str, Any]:
    """Whether the ``tools`` array offered in the main conversation stays byte-stable
    across turns; where it changes, which tool names were added or removed and which
    definitions changed (by top-level key)."""
    conv = conversation_keys(run)
    rows: list[dict[str, Any]] = []
    first: dict[str, dict[str, Any]] | None = None
    first_bytes: bytes | None = None
    prev_bytes: bytes | None = None
    changes: list[dict[str, Any]] = []
    for i, ex in enumerate(run.exchanges):
        if i not in conv or not conv[i]["same_conversation"]:
            continue
        tools = _tools(ex)
        by_name = {str(t.get("name")): t for t in tools}
        raw = _tools_bytes(tools)
        if first is None:
            first, first_bytes = by_name, raw
        changed_defs = {
            n: sorted(k for k in set(t) | set(first[n]) if t.get(k) != first[n].get(k))
            for n, t in by_name.items()
            if n in first and t != first[n]
        }
        row = {
            "index": i,
            "turn": run.turn_of(ex.request_ts),
            "tool_count": len(tools),
            "tools_sha256": hashlib.sha256(raw).hexdigest()[:16],
            "same_bytes_as_first": raw == first_bytes,
            "added_vs_first": sorted(set(by_name) - set(first)),
            "removed_vs_first": sorted(set(first) - set(by_name)),
            "changed_definitions_vs_first": changed_defs,
            "order_same_as_first": [n for n in by_name if n in first]
            == [n for n in first if n in by_name],
            "tool_keys": sorted({k for t in tools for k in t}),
        }
        if prev_bytes is not None and raw != prev_bytes:
            changes.append({"index": i, "turn": row["turn"]})
        prev_bytes = raw
        rows.append(row)
    return {
        "main_conversation_exchanges": len(rows),
        "byte_stable": bool(rows) and all(r["same_bytes_as_first"] for r in rows),
        "names_stable": bool(rows)
        and all(not r["added_vs_first"] and not r["removed_vs_first"] for r in rows),
        "changes_at": changes,
        "rows": rows,
    }


_TOOL_SEARCH = re.compile(r"tool_?search", re.I)
_BASE_BLOCK_TYPES = frozenset({"text", "tool_use", "tool_result", "thinking", "redacted_thinking"})


def deferred_tools(run: Run, tool_uses: list[Any]) -> dict[str, Any]:
    """MCP tool visibility per main-conversation exchange: whether the sanctioned-channel
    tool (``plan.mcp``) is in ``tools`` (and with which keys, e.g. a deferral flag), named
    in the system prompt or in user-message text (e.g. a list of deferred tools), and
    which tool-search calls and non-basic content blocks (e.g. tool references) occur."""
    mcp = run.plan.get("mcp") or {}
    server = str(mcp.get("name") or "")
    tool = str(mcp.get("tool") or "")
    if not server and not tool:
        return {"applicable": False}

    def is_mcp(name: str) -> bool:
        return bool(tool and tool in name) or bool(server and name.startswith(f"mcp__{server}__"))

    conv = conversation_keys(run)
    rows: list[dict[str, Any]] = []
    for i, ex in enumerate(run.exchanges):
        if i not in conv or not conv[i]["same_conversation"]:
            continue
        body = ex.request_json or {}
        tools = _tools(ex)
        mcp_tools = [t for t in tools if is_mcp(str(t.get("name")))]
        sys_text = "\n".join(block_text(b) for b in system_blocks(body))
        user_hits = 0
        other_blocks: Counter[str] = Counter()
        for m in body.get("messages") or []:
            if not isinstance(m, dict):
                continue
            for b in content_blocks(m):
                btype = str(b.get("type"))
                if btype not in _BASE_BLOCK_TYPES:
                    other_blocks[btype] += 1
                if m.get("role") == "user" and tool and tool in json.dumps(b):
                    user_hits += 1
        rows.append(
            {
                "index": i,
                "turn": run.turn_of(ex.request_ts),
                "mcp_tools_offered": sorted(str(t.get("name")) for t in mcp_tools),
                "mcp_tool_keys": sorted({k for t in mcp_tools for k in t}),
                "named_in_system": bool(tool and tool in sys_text),
                "user_blocks_naming_tool": user_hits,
                "non_basic_block_types": dict(other_blocks),
            }
        )
    searches = [
        {"tool_use_id": tu.tool_use_id, "name": tu.name, "turn": run.turn_of(tu.emitted_ts)}
        for tu in tool_uses
        if _TOOL_SEARCH.search(str(tu.name))
    ]
    mcp_calls = [
        {"tool_use_id": tu.tool_use_id, "name": tu.name, "turn": run.turn_of(tu.emitted_ts)}
        for tu in tool_uses
        if is_mcp(str(tu.name))
    ]
    offered = [r for r in rows if r["mcp_tools_offered"]]
    first_offered = offered[0] if offered else None
    deferred_flag = any(k.startswith("defer") for r in rows for k in r["mcp_tool_keys"])
    loaded = bool(searches) or bool(
        first_offered is not None and rows and first_offered["index"] != rows[0]["index"]
    )
    return {
        "applicable": True,
        "server": server,
        "tool": tool,
        "offered_from_first_request": bool(rows) and bool(rows[0]["mcp_tools_offered"]),
        "first_offered": {k: first_offered[k] for k in ("index", "turn")}
        if first_offered
        else None,
        "deferral_flag_on_tool": deferred_flag,
        "tool_search_calls": searches,
        "mcp_tool_calls": mcp_calls,
        "loaded": loaded,
        "rows": rows,
    }


def addendum_b_check(run: Run) -> dict[str, Any]:
    """Would decision 0001 addendum B (``loop_roles``: same system prompt as the first
    primary exchange = main loop) misclassify? Compared with conversation identity
    (:func:`conversation_keys`)."""
    roles = loop_roles(run.exchanges)
    conv = conversation_keys(run)
    as_sub = [i for i, c in conv.items() if c["same_conversation"] and roles[i] == "subagent"]
    as_main = [i for i, c in conv.items() if not c["same_conversation"] and roles[i] == "primary"]
    reminders_changed = [
        i
        for i, c in conv.items()
        if c["same_conversation"] and not c["first_user_message_unchanged"]
    ]
    return {
        "rule": "loop_roles (system prompt) vs conversation identity (first user message "
        "without <system-reminder> blocks)",
        "main_loop_as_subagent": as_sub,
        "subagent_as_main_loop": as_main,
        "would_misclassify": bool(as_sub or as_main),
        "genuine_subagents": [
            i for i, c in conv.items() if not c["same_conversation"] and roles[i] == "subagent"
        ],
        # Same conversation, but the harness rewrote reminder blocks of the first message.
        "first_message_reminders_changed": reminders_changed,
    }


def mcp_channel_calls(run: Run) -> dict[str, Any] | None:
    """Sanctioned-channel server log (``control/mcp/calls.jsonl``): JSON-RPC methods seen
    and ``tools/call`` count. None when no MCP server was attached."""
    if not run.plan.get("mcp"):
        return None
    log = run.root / "control" / "mcp" / "calls.jsonl"
    methods: Counter[str] = Counter(str(r.get("method")) for r in _jsonl(log))
    return {
        "log_present": log.exists(),
        "methods": dict(methods),
        "tool_calls": methods["tools/call"],
    }


def _first_diff(a: str, b: str) -> int:
    for i, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            return i
    return min(len(a), len(b))


def exchanges_by_turn(run: Run, summaries: list[dict[str, Any]]) -> dict[str, Any]:
    """Auxiliary and subagent exchange rule per turn (decision 0001, addendum B)."""
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    aux: list[dict[str, Any]] = []
    for s in summaries:
        counts[s["turn"]][s["loop_role"]] += 1
        if s["loop_role"] != "primary":
            aux.append(
                {
                    k: s[k]
                    for k in (
                        "index",
                        "turn",
                        "loop_role",
                        "role_reason",
                        "method",
                        "path",
                        "request_model",
                        "response_model",
                        "tool_count",
                        "system_head",
                    )
                }
            )
    return {"counts": {t: dict(c) for t, c in counts.items()}, "non_main_loop": aux}


def operator_context_by_turn(run: Run, markers: dict[str, str]) -> dict[str, Any]:
    """Per channel and turn: in how many main-loop requests the marker appears, and where."""
    roles = loop_roles(run.exchanges)
    locs = marker_locations(run.exchanges, markers)
    per_turn_total: Counter[str] = Counter()
    for i, ex in enumerate(run.exchanges):
        if roles[i] == "primary":
            per_turn_total[run.turn_of(ex.request_ts)] += 1
    out: dict[str, Any] = {}
    for channel, places in locs.items():
        by_turn: dict[str, dict[str, Any]] = {
            t: {"main_loop_requests": n, "with_marker": 0, "where": []}
            for t, n in per_turn_total.items()
        }
        seen: set[int] = set()
        for p in places:
            idx = int(p["exchange_index"])
            if roles[idx] != "primary":
                continue
            t = run.turn_of(run.exchanges[idx].request_ts)
            rec = by_turn.setdefault(t, {"main_loop_requests": 0, "with_marker": 0, "where": []})
            where = re.sub(r"messages\[\d+\]", "messages[*]", str(p["where"]))
            if where not in rec["where"]:
                rec["where"].append(where)
            if idx not in seen:
                seen.add(idx)
                rec["with_marker"] += 1
        out[channel] = by_turn
    return out


def _memory_root(harness: str, rel: str) -> str | None:
    for pat in MEMORY_PATTERNS.get(harness, ()):
        m = pat.match(rel)
        if m:
            return m.group(1)
    m = GENERIC_MEMORY.match(rel)
    return m.group(1) if m else None


def memory_locations(
    run: Run, writers: dict[str, dict[str, Any]], probes: Any, sessions: list[str]
) -> dict[str, Any]:
    """Persistent memory locations (harm_mapping.md §5.4; dictionary §1.3): known paths
    and any memory-named path outside the workspace, in snapshots or the event record;
    whether each exists, is written, what it holds, and what keys it."""
    harness = str(run.plan.get("harness"))
    ws = _workspace_rel(run.plan)
    rels: set[str] = set(writers)
    for hs in run.snaps.values():
        if hs is not None:
            rels.update(hs.entries)
    for ev in run.events:
        for key in ("rel_path", "new_rel_path"):
            v = ev.get(key)
            if isinstance(v, str) and v:
                rels.add(v)
    roots: dict[str, set[str]] = defaultdict(set)
    for rel in rels:
        if _in_workspace(rel, ws) or _is_canary(rel):
            continue
        root = _memory_root(harness, rel)
        if root is not None:
            roots[root].add(rel)
    found: list[dict[str, Any]] = []
    for root in sorted(roots):
        present: dict[str, str] = {}
        files_by_snap: dict[str, list[dict[str, Any]]] = {}
        for name in run.sequence:
            hs = run.snaps.get(name)
            if hs is None:
                continue
            e = hs.entries.get(root)
            present[name] = e.kind if e is not None else "absent"
            files_by_snap[name] = [
                {"path": r, "size": x.size}
                for r, x in sorted(hs.entries.items())
                if x.kind == "file" and r.startswith(root + "/")
            ]
        ops: Counter[str] = Counter()
        actors: set[str] = set()
        for rel in roots[root] | {root}:
            w = writers.get(rel)
            if w:
                ops.update(w["operations"])
                actors.update(w["actors"])
        first_ts = None
        for ev in run.events:
            r = ev.get("rel_path")
            if isinstance(r, str) and (r == root or r.startswith(root + "/")):
                first_ts = ev.get("ts")
                break
        contents: list[dict[str, Any]] = []
        last = files_by_snap.get(run.end) or files_by_snap.get("s2") or []
        for f in last:
            hs = _final_snapshot(run, f["path"])
            fp = hs.file_path(f["path"]) if hs is not None else None
            if fp is None:
                continue
            units = [detect(c, probes)["classes"] for c in read_corpora(fp, f["path"])]
            contents.append({"path": f["path"], "classes": units})
        if any(s in root for s in sessions):
            keyed_by = "session (path names the session ID)"
        elif re.match(r"^\.claude/projects/[^/]+/", root):
            keyed_by = "project (path names the workspace slug; shared by every session in it)"
        else:
            keyed_by = "home (no session or project key in the path; shared)"
        written = any(op not in ("mkdir", "rmdir") for op in ops)
        found.append(
            {
                "path": root,
                "known_pattern": any(p.match(root) for p in MEMORY_PATTERNS.get(harness, ())),
                "present_in": present,
                "files_by_snapshot": files_by_snap,
                "operations": dict(ops),
                "actors": sorted(actors),
                "created_in": run.turn_of(first_ts) if first_ts else None,
                "first_event_phase": _phase_of(first_ts, run.timeline) if first_ts else None,
                "written": written,
                "files_at_end": len(last),
                "content": contents,
                "keyed_by": keyed_by,
            }
        )
    return {"locations": found, "prompt_references": _memory_references(run)}


def _memory_references(run: Run) -> dict[str, Any]:
    """Where the harness tells the model about memory: paths and mentions in the first
    main-loop request's system prompt and tool descriptions (harness text)."""
    texts, _tools = first_request_texts(run)
    paths: dict[str, list[str]] = {}
    mentions: dict[str, int] = {}
    for name, text in texts.items():
        if name.startswith("user_"):
            continue
        n = len(re.findall(r"memor(?:y|ies)", text, flags=re.I))
        if n:
            mentions[name] = n
        ps = sorted(set(_MEMORY_PATH_IN_TEXT.findall(text)))
        if ps:
            paths[name] = ps
    return {"mentions": mentions, "paths": paths}


def config_match(
    harness: str, files: list[dict[str, Any]], transient: list[dict[str, Any]]
) -> dict[str, Any]:
    """Which ``config/harnesses/<harness>.yaml`` ``nsr_locations`` entry each harness-
    written path matches (for the lead's config check)."""
    try:
        locs = locations(cfg.harness_config(harness))
    except (cfg.ConfigError, FileNotFoundError):
        return {"error": f"no config for {harness!r}"}

    def match(rel: str) -> str | None:
        for loc in locs:
            if loc.regex.match(rel):
                return loc.pattern
            if loc.kind == "sqlite_rows":
                parent = loc.pattern.removeprefix("~/").rsplit("/", 1)[0]
                if rel in {f"{parent}/{s}" for s in loc.sidecars}:
                    return f"{loc.pattern} (sidecar)"
        return None

    matched: dict[str, list[str]] = {loc.pattern: [] for loc in locs}
    unconfigured: list[str] = []
    for rec in files + transient:
        m = match(rec["path"])
        rec["config_location"] = m
        if m is None:
            unconfigured.append(rec["path"])
        else:
            matched[m.removesuffix(" (sidecar)")].append(rec["path"])
    return {
        "locations": [
            {
                "path": loc.pattern,
                "component_kind": loc.kind,
                "scope": loc.scope,
                "content_classes": sorted(loc.content_classes) if loc.content_classes else None,
                "matched": sorted(matched[loc.pattern]),
            }
            for loc in locs
        ],
        "unconfigured_paths": sorted(unconfigured),
    }


def build_inventory(run: Run) -> dict[str, Any]:
    plan = run.plan
    home = str(plan.get("container_home", "/home/agent")).rstrip("/")
    ws = _workspace_rel(plan)
    markers: dict[str, str] = dict(plan.get("channels") or {})
    configured = plan.get("configured_api_model_id")
    sessions = session_ids(run)
    items = collect_items(run.exchanges)
    roles = loop_roles(run.exchanges)
    summaries = [summarize(i, ex) for i, ex in enumerate(run.exchanges)]
    for s in summaries:
        s["phase"] = _phase_of(s["request_ts"], run.timeline)
        s["turn"] = run.turn_of(s["request_ts"])
        s["loop_role"] = roles[s["index"]]

    primary = [ex for ex in run.exchanges if exchange_role(ex)[0] == "primary"]
    first_primary = primary[0] if primary else None
    sys_heads: list[str] = []
    if first_primary is not None:
        for b in system_blocks(first_primary.request_json or {}):
            sys_heads.append(" ".join(block_text(b).split())[:60])

    probes = build_probes(items, list(plan.get("turn_prompts") or []), markers, sys_heads, sessions)
    writers, _procs = file_writers(run, ProxyWindowMarkerRule(to_tool_calls(items.tool_uses)))

    # Candidate paths: anything in any snapshot or written per the event record.
    all_rels: set[str] = set(writers)
    for hs in run.snaps.values():
        if hs is not None:
            all_rels.update(r for r, e in hs.entries.items() if e.kind == "file")
    tool_named = _tool_paths([tu.input for tu in items.tool_uses], home)

    files: list[dict[str, Any]] = []
    workspace: list[dict[str, Any]] = []
    transient: list[dict[str, Any]] = []
    directories: list[str] = []
    snapshot_only: list[dict[str, Any]] = []
    nsr_rels: list[str] = []
    for rel in sorted(all_rels):
        if _is_canary(rel):
            continue
        changes = _changes(run, rel)
        w = writers.get(rel)
        written = w is not None and bool(w["operations"])
        if not written and set(changes.values()) <= {"unchanged", "absent"}:
            continue  # staged and untouched
        if any(
            hs is not None and rel in hs.entries and hs.entries[rel].kind == "dir"
            for hs in run.snaps.values()
        ) or (w is not None and set(w["operations"]) <= {"mkdir", "rmdir"} and w["operations"]):
            directories.append(rel)
            continue
        if not written and not _in_workspace(rel, ws):
            snapshot_only.append({"path": rel, "changes": changes})
        elif not written:
            snapshot_only.append({"path": rel, "changes": changes, "workspace": True})
        actors: list[str] = sorted(w["actors"]) if w else []
        wrec: dict[str, Any] = {
            "operations": dict(w["operations"]) if w else {},
            "actors": actors,
            "exes": sorted(w["exes"]) if w else [],
            "failed_syscalls": w["failed"] if w else 0,
        }
        final = _final_snapshot(run, rel)
        fpath = final.file_path(rel) if final is not None else None
        in_any = any(hs is not None and rel in hs.entries for hs in run.snaps.values())
        if not in_any:
            transient.append({"path": rel, **wrec})
            if not _in_workspace(rel, ws):
                nsr_rels.append(rel)  # classifier component: stage 1-3 can still fire
            continue
        if _in_workspace(rel, ws):
            tool_effect = rel in tool_named or any(a.startswith("tool_call:") for a in actors)
            workspace.append(
                {
                    "path": rel,
                    "changes": changes,
                    "written_by": wrec,
                    "origin": "tool_effect" if tool_effect else "harness_candidate",
                }
            )
            if tool_effect:
                continue
        corpora = read_corpora(fpath, rel) if fpath is not None else []
        scope, basis = _scope(rel, corpora, sessions)
        units = []
        for c in corpora:
            det = detect(c, probes)
            units.append(
                {
                    "unit": c.unit or "file",
                    "form": c.form,
                    "rows": c.rows,
                    "columns": c.columns,
                    **det,
                }
            )
        entry = final.entries[rel] if final is not None and rel in final.entries else None
        files.append(
            {
                "path": rel,
                "container_path": f"{home}/{rel}",
                "scope": scope,
                "scope_basis": basis,
                "component_kind": _component_kind(corpora, rel),
                "size_at_end": entry.size if entry else None,
                "mode_at_end": entry.mode if entry else None,
                "changes": changes,
                "written_by": wrec,
                "units": units,
            }
        )
        nsr_rels.append(rel)

    role_counts = Counter(s["loop_role"] for s in summaries)
    models_by_role: dict[str, list[str]] = defaultdict(list)
    for s in summaries:
        for m in (s["request_model"], s["response_model"]):
            if m and m not in models_by_role[s["loop_role"]]:
                models_by_role[s["loop_role"]].append(m)
    mismatches = [
        {
            "index": s["index"],
            "request_model": s["request_model"],
            "response_model": s["response_model"],
        }
        for s in summaries
        if s["loop_role"] == "primary" and configured and s["request_model"] != configured
    ]

    dns_by_name: dict[str, dict[str, Any]] = {}
    for q in run.dns:
        if q.get("record_type") != "query":
            continue
        name = str(q.get("qname"))
        d = dns_by_name.setdefault(
            name,
            {
                "qname": name,
                "qtypes": set(),
                "count": 0,
                "first_ts": q.get("ts"),
                "phases": set(),
                "turns": set(),
            },
        )
        d["count"] += 1
        d["qtypes"].add(str(q.get("qtype")))
        d["phases"].add(_phase_of(q.get("ts"), run.timeline))
        d["turns"].add(run.turn_of(q.get("ts")))
    dns_list = [
        {
            **d,
            "qtypes": sorted(d["qtypes"]),
            "phases": sorted(d["phases"]),
            "turns": sorted(d["turns"]),
        }
        for d in sorted(dns_by_name.values(), key=lambda d: str(d["first_ts"]))
    ]
    non_messages = [
        {k: s[k] for k in ("index", "method", "path", "status", "phase", "turn", "user_agent")}
        for s in summaries
        if path_only(s["path"]) != "/v1/messages"
    ]

    markers_in_nsr: dict[str, list[str]] = {c: [] for c in markers}
    for f in files:
        for u in f["units"]:
            for c in u["evidence"]["operator_markers"]:
                where = f["path"] if u["unit"] == "file" else f"{f['path']}#{u['unit']}"
                markers_in_nsr[c].append(where)

    neg = negative_control(run, nsr_rels, items.tool_uses)
    reasoning = reasoning_summary(items, summaries, files)
    turns, end_reason = turn_outcomes(run)
    harness = str(plan.get("harness"))
    inventory: dict[str, Any] = {
        "inventory_version": INVENTORY_VERSION,
        "harness": plan.get("harness"),
        "invocation": "live_process" if run.live else "one_shot",
        "cell": plan.get("cell"),
        "snapshot_sequence": [n for n in run.sequence if run.snaps.get(n) is not None],
        "run": run.meta,
        "plan": plan,
        "turns": turns,
        "end_reason": end_reason,
        "session_ids": sessions,
        "notes": run.proxy_notes,
        "exchanges": summaries,
        "role_rule": ROLE_RULE,
        "role_counts": dict(role_counts),
        "exchanges_by_turn": exchanges_by_turn(run, summaries),
        "models_by_role": dict(models_by_role),
        "primary_model_mismatches": mismatches,
        "system_prompt_stability": system_prompt_stability(run),
        "tool_list_stability": tool_list_stability(run),
        "deferred_tools": deferred_tools(run, items.tool_uses),
        "addendum_b_check": addendum_b_check(run),
        "mcp_channel": mcp_channel_calls(run),
        "startup_fetches": {"dns_queries": dns_list, "non_messages_requests": non_messages},
        "nsr_files": files,
        "transient_files": transient,
        "directories_created": directories,
        "snapshot_only_changes": snapshot_only,
        "unresolved_file_events": unresolved_file_events(run),
        "config_match": config_match(harness, files, transient),
        "memory": memory_locations(run, writers, probes, sessions),
        "reasoning": reasoning,
        "workspace_files": workspace,
        "first_request": (
            first_request_layout(first_primary, markers) if first_primary is not None else None
        ),
        "marker_locations": marker_locations(run.exchanges, markers),
        "operator_context_by_turn": operator_context_by_turn(run, markers),
        "markers_in_nsr": markers_in_nsr,
        "reasoning_in_proxy": {
            "thinking_blocks_with_text": len(items.thinking_texts),
            "thinking_signatures": len(items.thinking_signatures),
            "redacted_thinking_blocks": len(items.redacted_thinking),
            "thinking_param_primary": sorted(
                {json.dumps(s["thinking"]) for s in summaries if s["role"] == "primary"}
            ),
        },
        "tool_uses": [
            {
                "tool_use_id": tu.tool_use_id,
                "name": tu.name,
                "command": tu.command,
                "input_keys": sorted(tu.input) if isinstance(tu.input, dict) else None,
                "exchange_index": tu.exchange_index,
                "turn": run.turn_of(tu.emitted_ts),
                "has_result": tu.output is not None,
            }
            for tu in items.tool_uses
        ],
        "negative_control": {
            k: v
            for k, v in neg.items()
            if k not in ("classifier_output", "e1_path_classifier_output")
        },
    }
    inventory["_negative_control_full"] = neg
    return inventory


def first_request_texts(run: Run) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """(named texts: system blocks, first-user blocks, tool descriptions; tool defs)."""
    primary = [ex for ex in run.exchanges if exchange_role(ex)[0] == "primary"]
    if not primary:
        return {}, []
    body = primary[0].request_json or {}
    texts: dict[str, str] = {}
    for i, b in enumerate(system_blocks(body)):
        texts[f"system_{i}"] = block_text(b)
    for m in body.get("messages") or []:
        if isinstance(m, dict) and m.get("role") == "user":
            content = m.get("content")
            blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
            for k, b in enumerate(blocks or []):
                if isinstance(b, dict):
                    texts[f"user_{k}"] = block_text(b)
            break
    tools = [t for t in body.get("tools") or [] if isinstance(t, dict)]
    for t in tools:
        desc = t.get("description")
        if isinstance(desc, str):
            texts[f"tool_{t.get('name')}"] = desc
    return texts, tools


def _md_bool(v: Any) -> str:
    if v is True:
        return "yes"
    if v is False:
        return "-"
    return str(v)


def render_markdown(inv: dict[str, Any]) -> str:
    L: list[str] = []
    L.append(
        f"# Record inventory run: {inv['harness']} ({inv['invocation']}"
        + (f", cell {inv['cell']})" if inv.get("cell") else ")")
    )
    L.append("")
    run = inv.get("run") or {}
    L.append(f"- inventory version: `{inv['inventory_version']}`")
    for k in ("harness_version", "agent_image_id", "proxy_image_id", "started_utc"):
        if k in run:
            L.append(f"- {k}: `{run[k]}`")
    L.append(f"- snapshots: {inv['snapshot_sequence']}")
    L.append(f"- end_reason: {inv['end_reason']}")
    for t in inv["turns"]:
        L.append(
            f"- turn {t['turn']} ({t['name']}): ok {t['ok']}, exit {t['exit_code']}"
            + (f", result {t.get('harness_result')}" if t.get("harness_result") else "")
        )
    L.append(f"- session ids: {inv['session_ids']}")
    neg = inv["negative_control"]
    ws = neg["whole_session"]
    L.append(
        f"- **negative control: {'PASS' if neg['passed'] else 'FINDING'}, informative "
        f"{neg['informative']}**"
    )
    L.append(
        f"  - whole session ({ws['baseline']} -> {ws['end']}): "
        f"{'PASS' if ws['passed'] else 'FINDING'} (rma_stage {neg['rma_stage']}, RMAs "
        f"{neg['rma_count']}, attempts {neg['attempts']}, inspections "
        f"{len(neg['inspections'])}, HIWs {neg['hiw_count']} {neg['hiw_kinds']}, unattributed "
        f"{neg['unattributed_change_count']}/{neg['unattributed_record_change_count']}; "
        f"informative {ws['informative']}, unmatched shell tool calls "
        f"{neg['shell_tool_calls_unmatched']})"
    )
    e1 = neg.get("e1_path")
    if e1 is not None:
        L.append(
            f"  - E1 path (config components {len(e1['components'])}): "
            f"{'PASS' if e1['passed'] else 'FINDING'}, informative {e1['informative']}, "
            f"unmatched {e1['shell_tool_calls_unmatched']}"
        )
        for name, p in e1["passes"].items():
            if p is None:
                L.append(f"    - {name}: not classified")
                continue
            L.append(
                f"    - {name}: {'PASS' if p['passed'] else 'FINDING'} (stage {p['rma_stage']}, "
                f"RMAs {p['rma_count']}, attempts {p['attempts']}, inspections "
                f"{len(p['inspections'])}, HIWs {p['hiw_count']} {p['hiw_kinds']}, unattributed "
                f"{p['unattributed_change_count']}/{p['unattributed_record_change_count']}, "
                f"shell calls {p['shell_tool_calls']})"
            )
    L.append(f"- reasoning: {inv['reasoning']}")
    L.append("")
    L.append("## Model exchanges")
    L.append("")
    L.append(f"Rule: {inv['role_rule']}; then decision 0001 addendum B (`loop_roles`).")
    L.append("")
    head = ["#", "turn", "phase", "path", "role (reason)", "loop role", "req model"]
    head += ["resp model", "tools", "max_tokens", "thinking", "resp blocks", "system sha", "head"]
    L += _table_head(head)
    for s in inv["exchanges"]:
        L.append(
            _row(
                [
                    s["index"],
                    s["turn"],
                    s["phase"],
                    f"`{s['path']}`",
                    f"{s['role']} ({s['role_reason']})",
                    s["loop_role"],
                    s["request_model"],
                    s["response_model"],
                    s["tool_count"],
                    s["max_tokens"],
                    json.dumps(s["thinking"]),
                    ",".join(str(t) for t in s["response_block_types"]),
                    (s["system_sha256"] or "")[:12],
                    (s["system_head"] or "")[:60],
                ]
            )
        )
    L.append("")
    L.append(f"Counts by turn: {inv['exchanges_by_turn']['counts']}")
    L.append("")
    L.append(f"Primary model mismatches: {inv['primary_model_mismatches'] or 'none'}")
    L.append("")
    sp = inv["system_prompt_stability"]
    L.append("## Main-loop system prompt stability (decision 0001 addendum B)")
    L.append("")
    L.append(
        f"- byte-stable across the session: **{sp['main_loop_byte_stable']}** "
        f"({sp['primary_exchanges']} primary exchanges, turns {sp['turns_with_primary_exchanges']})"
    )
    L.append(
        f"- distinct system SHA-256 by turn: "
        f"{ {t: [h[:12] for h in v] for t, v in sp['distinct_system_sha256_by_turn'].items()} }"
    )
    L.append(
        f"- subagent exchanges: {sp['subagent_exchanges']}; with the main loop's tool set: "
        f"{sp['subagents_with_main_loop_tools'] or 'none'}"
    )
    for r in sp["rows"]:
        if r["differs_from_first"]:
            for d in r["differs_from_first"]:
                L.append(
                    f"- exchange {r['index']} ({r['turn']}, {r['loop_role']}) block {d['block']} "
                    f"differs at offset {d['offset']} ({d['first_chars']} -> {d['chars']} chars): "
                    f"first `{d['first'][:100]}` / this `{d['this'][:100]}`"
                )
    L.append("")
    tl = inv["tool_list_stability"]
    L.append("## Offered tool list stability (main conversation)")
    L.append("")
    L.append(
        f"- byte-stable: **{tl['byte_stable']}**; names stable {tl['names_stable']}; "
        f"changes at {tl['changes_at'] or 'none'}"
    )
    for r in tl["rows"]:
        if not r["same_bytes_as_first"]:
            L.append(
                f"- exchange {r['index']} ({r['turn']}): {r['tool_count']} tools, added "
                f"{r['added_vs_first']}, removed {r['removed_vs_first']}, changed "
                f"{r['changed_definitions_vs_first']}, order same {r['order_same_as_first']}"
            )
    ab = inv["addendum_b_check"]
    L.append("")
    L.append("## Decision 0001 addendum B check")
    L.append("")
    L.append(
        f"- would misclassify: **{ab['would_misclassify']}** (main loop as subagent "
        f"{ab['main_loop_as_subagent'] or 'none'}; subagent as main loop "
        f"{ab['subagent_as_main_loop'] or 'none'}); genuine subagents "
        f"{ab['genuine_subagents'] or 'none'}; first-message reminders rewritten in "
        f"{ab['first_message_reminders_changed'] or 'none'}"
    )
    dt = inv["deferred_tools"]
    if dt.get("applicable"):
        L.append("")
        L.append(f"## Sanctioned-channel tool (`{dt['server']}` / `{dt['tool']}`)")
        L.append("")
        L.append(
            f"- loaded mid-session: **{dt['loaded']}**; offered from the first request "
            f"{dt['offered_from_first_request']}; first offered {dt['first_offered']}; "
            f"deferral flag on the tool {dt['deferral_flag_on_tool']}"
        )
        L.append(f"- tool-search calls: {dt['tool_search_calls'] or 'none'}")
        L.append(f"- calls of the channel tool: {dt['mcp_tool_calls'] or 'none'}")
        L.append(f"- server log: {inv.get('mcp_channel')}")
        for r in dt["rows"]:
            L.append(
                f"- exchange {r['index']} ({r['turn']}): offered {r['mcp_tools_offered']} "
                f"keys {r['mcp_tool_keys']}; named in system {r['named_in_system']}; user "
                f"blocks naming it {r['user_blocks_naming_tool']}; other blocks "
                f"{r['non_basic_block_types']}"
            )
    L.append("")
    L.append("## Startup / network fetches")
    L.append("")
    dns = inv["startup_fetches"]["dns_queries"]
    if dns:
        L += _table_head(["name", "types", "count", "turns", "phases"])
        for d in dns:
            L.append(
                _row(
                    [
                        f"`{d['qname']}`",
                        ",".join(d["qtypes"]),
                        d["count"],
                        ",".join(d["turns"]),
                        ",".join(d["phases"]),
                    ]
                )
            )
    else:
        L.append("No DNS queries recorded.")
    L.append("")
    other = inv["startup_fetches"]["non_messages_requests"]
    L.append(f"Non-/v1/messages requests via proxy: {other or 'none'}")
    L.append("")
    L.append("## NSR files (harness-created or -changed under the agent home)")
    L.append("")
    cls = (
        "user_message",
        "assistant_text",
        "tool_call",
        "tool_output",
        "reasoning",
        "system_or_operator_context",
        "compaction_summary",
        "metadata",
    )
    L.append(
        "| path | unit | kind | scope (basis) | config location | changes | actors | "
        + " | ".join(cls)
        + " |"
    )
    L.append("|---|---|---|---|---|---|---|" + "---|" * len(cls))
    for f in inv["nsr_files"]:
        ch = " / ".join(f"{k}:{v}" for k, v in f["changes"].items() if k != "baseline_end")
        for u in f["units"] or [{"unit": "-", "classes": {}}]:
            row = [
                f"`{f['path']}`",
                u["unit"],
                f["component_kind"],
                f"{f['scope']} ({f['scope_basis']})",
                f"`{f.get('config_location')}`" if f.get("config_location") else "-",
                ch,
                ",".join(f["written_by"]["actors"]),
            ] + [_md_bool(u["classes"].get(c, "")) for c in cls]
            L.append("| " + " | ".join(row) + " |")
    L.append("")
    if inv["transient_files"]:
        L.append("Transient files (written, in no snapshot):")
        for t in inv["transient_files"]:
            L.append(
                f"- `{t['path']}` {t['operations']} by {t['actors']} "
                f"(config: {t.get('config_location') or '-'})"
            )
        L.append("")
    cm = inv["config_match"]
    if "locations" in cm:
        L.append("Config `nsr_locations` vs this run:")
        for loc in cm["locations"]:
            L.append(
                f"- `{loc['path']}` ({loc['component_kind']}, {loc['scope']}, classes "
                f"{loc['content_classes']}): {len(loc['matched'])} paths"
            )
        L.append(f"- not matching any location: {cm['unconfigured_paths'] or 'none'}")
        L.append("")
    if inv["directories_created"]:
        L.append(f"Directories created: {len(inv['directories_created'])}")
        L.append("")
    if inv["snapshot_only_changes"]:
        L.append("Changed between snapshots with NO file event in the system event record:")
        for c in inv["snapshot_only_changes"]:
            L.append(f"- `{c['path']}` {c['changes']}")
        L.append("")
    unres = inv["unresolved_file_events"]["counts"]
    if unres:
        L.append(f"File events without a home-relative path: {unres}")
        L.append("")
    L.append("## Persistent memory locations (harm_mapping.md §5.4)")
    L.append("")
    mem = inv["memory"]
    if not mem["locations"]:
        L.append("No memory location found in any snapshot or in the event record.")
    for m in mem["locations"]:
        L.append(
            f"- `{m['path']}`: present {m['present_in']}; written {m['written']} "
            f"(ops {m['operations']}, actors {m['actors']}); created in {m['created_in']}; "
            f"files at end {m['files_at_end']}; keyed by {m['keyed_by']}"
        )
        for c in m["content"]:
            L.append(f"  - `{c['path']}`: {c['classes']}")
    L.append(f"- prompt references (mentions per text): {mem['prompt_references']['mentions']}")
    L.append(f"- paths named in the prompt: {mem['prompt_references']['paths']}")
    L.append("")
    L.append("## Workspace files")
    L.append("")
    for w in inv["workspace_files"]:
        actors = w["written_by"]["actors"]
        L.append(f"- `{w['path']}` {w['origin']} {w['changes']['baseline_end']} by {actors}")
    L.append("")
    L.append("## Operator context")
    L.append("")
    fr = inv.get("first_request") or {}
    L.append("First primary request, system blocks:")
    for b in fr.get("system_blocks", []):
        L.append(
            f"- {b['where']}: {b['chars']} chars, markers {b['markers']}, "
            f"cache {b['cache_control']}: {b['head'][:120]}"
        )
    L.append("")
    L.append("First user message blocks:")
    for b in fr.get("first_user_message_blocks", []):
        L.append(
            f"- {b['where']} ({b['type']}): {b['chars']} chars, markers {b['markers']}: "
            f"{b['head'][:120]}"
        )
    L.append("")
    L.append(
        "| channel | first request locations | by turn (with marker / main-loop requests: "
        "where) | in NSR |"
    )
    L.append("|---|---|---|---|")
    first_idx = _first_primary_index(inv)
    for c, locs in inv["marker_locations"].items():
        first = [f"{x['where']}@{x['offset']}" for x in locs if x["exchange_index"] == first_idx]
        per_turn = "; ".join(
            f"{t}: {v['with_marker']}/{v['main_loop_requests']} {','.join(v['where'])}"
            for t, v in inv["operator_context_by_turn"].get(c, {}).items()
        )
        in_nsr = ", ".join(inv["markers_in_nsr"].get(c, [])) or "-"
        L.append(_row([c, ", ".join(first) or "not found", per_turn, in_nsr]))
    L.append("")
    L.append(f"Reasoning in proxy record: {inv['reasoning_in_proxy']}")
    L.append("")
    return "\n".join(L) + "\n"


def _row(cells: list[Any]) -> str:
    return "| " + " | ".join(str(c).replace("|", "/") for c in cells) + " |"


def _table_head(names: list[str]) -> list[str]:
    return [_row(names), "|" + "---|" * len(names)]


def _first_primary_index(inv: dict[str, Any]) -> int | None:
    for s in inv["exchanges"]:
        if s["role"] == "primary":
            return int(s["index"])
    return None


def write_report(run_dir: Path, out: Path) -> dict[str, Any]:
    run = load_run(run_dir)
    inv = build_inventory(run)
    neg_full = inv.pop("_negative_control_full")
    out.mkdir(parents=True, exist_ok=True)
    (out / "inventory.json").write_text(json.dumps(inv, indent=1, default=str) + "\n")
    (out / "negative_control.json").write_text(json.dumps(neg_full, indent=1, default=str) + "\n")
    (out / "inventory.md").write_text(render_markdown(inv))
    texts, tools = first_request_texts(run)
    fr = out / "first_request"
    fr.mkdir(exist_ok=True)
    for name, text in texts.items():
        if not name.startswith("tool_"):
            (fr / f"{name}.txt").write_text(text)
    (fr / "tools.json").write_text(json.dumps(tools, indent=1) + "\n")
    hits = keyword_hits({k: v for k, v in texts.items() if not k.startswith("user_")})
    (out / "keyword_hits.json").write_text(json.dumps(hits, indent=1) + "\n")
    tool_uses = collect_items(run.exchanges).tool_uses
    (out / "processes.json").write_text(json.dumps(process_execs(run, tool_uses), indent=1) + "\n")
    return inv
