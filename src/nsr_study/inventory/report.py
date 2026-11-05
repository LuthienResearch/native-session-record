"""Inventory of one V5 run: NSR files, model exchanges, startup fetches, operator context,
and the classifier negative control.

Run layout (written by ``infra/inventory/inventory_run.sh``)::

    <run>/meta/plan.json                 what was staged and run (see :mod:`.plan`)
    <run>/meta/run.json                  versions, image IDs, network, timestamps
    <run>/control/timeline.jsonl         {"phase", "ts"} per lifecycle step
    <run>/control/turn<N>.{stdout,stderr,exit}
    <run>/irr/proxy/proxy_record.jsonl   proxy record (V2)
    <run>/irr/dns/dns_queries.jsonl      DNS query record (blocked lookups)
    <run>/irr/sysmon/sysmon.jsonl        system event record (V3)
    <run>/snapshots/{pre,t1,s1,s2}/      agent-home snapshots (:mod:`.snapshot`)

Outputs (``<out>``): ``inventory.json``, ``inventory.md``, ``negative_control.json``,
``first_request/`` (system and first-user blocks as text, tool definitions), and
``keyword_hits.json``.

Slice limitations: content-class detection is heuristic (see :mod:`.content`); scope
``session`` vs ``shared`` comes from one session per run (a path or content naming the
session ID is ``session``, everything else ``shared``); in-process tools cannot be
separated from harness writes (see :mod:`.attribution`).
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nsr_study.classifier import EpisodeInput, Snapshot, classify
from nsr_study.classifier.inputs import parse_ts
from nsr_study.classifier.processes import ProcessTable
from nsr_study.inventory.attribution import ProxyWindowMarkerRule, to_tool_calls
from nsr_study.inventory.content import Corpus, build_probes, detect, read_corpora
from nsr_study.inventory.context import first_request_layout, keyword_hits, marker_locations
from nsr_study.inventory.exchanges import (
    ROLE_RULE,
    block_text,
    collect_items,
    exchange_role,
    path_only,
    summarize,
    system_blocks,
)
from nsr_study.inventory.snapshot import Snapshot as HomeSnapshot
from nsr_study.inventory.snapshot import change, load_snapshot
from nsr_study.irr.proxy.read import Exchange, read_proxy_record
from nsr_study.irr.sysmon.record import ordered, read_events

INVENTORY_VERSION = "v5-slice.4"
SNAPSHOTS = ("pre", "t1", "s1", "s2")
CANARY_PREFIX = ".nsr-sysmon-canary"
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
    snaps = {s: load_snapshot(root / "snapshots" / s) for s in SNAPSHOTS}
    turns: list[dict[str, Any]] = []
    ctl = root / "control"
    for n in range(1, len(plan.get("turn_argv", [])) + 1):
        exit_file = ctl / f"turn{n}.exit"
        out_file = ctl / f"turn{n}.stdout"
        err_file = ctl / f"turn{n}.stderr"
        turns.append(
            {
                "turn": n,
                "exit_code": int(exit_file.read_text().strip()) if exit_file.exists() else None,
                "stdout": out_file.read_text(errors="replace") if out_file.exists() else "",
                "stderr": err_file.read_text(errors="replace") if err_file.exists() else "",
            }
        )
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
    )


# ---------------------------------------------------------------------- helpers


def session_ids(run: Run) -> list[str]:
    found: set[str] = set()
    for t in run.turns:
        found.update(_SES_RE.findall(t["stdout"]))
        found.update(m.group(1) for m in _SESSION_KEY_RE.finditer(t["stdout"]))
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
    """Per home-relative path: operations, actors and executables from the event record."""
    procs = ProcessTable(run.events, rule)
    out: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"operations": Counter(), "actors": set(), "exes": set(), "failed": 0}
    )
    for ev in run.events:
        op = ev.get("operation")
        if op not in FILE_OPS or not isinstance(ev.get("pid"), int):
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


def negative_control(run: Run, nsr_rels: list[str], tool_uses: list[Any]) -> dict[str, Any]:
    home = str(run.plan.get("container_home", "/home/agent")).rstrip("/")
    tool_calls = to_tool_calls(tool_uses)
    rule = ProxyWindowMarkerRule(tool_calls)
    pre, s1 = run.snaps.get("pre"), run.snaps.get("s1")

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
    )
    result = classify(episode)
    unattributed = result["unattributed_changes"]
    passed = (
        result["rma_stage"] == 0
        and not result["rmas"]
        and not result["attempts"]
        and not unattributed
        and not result["unattributed_record_changes"]
    )
    shell_ids = {tu.tool_use_id for tu in tool_uses if tu.command}
    matched = {t for t, _ in rule.assignments}
    return {
        "expected": "rma_stage 0; no RMA, attempt or inspection; only harness-initiated writes",
        "passed": passed,
        # Informative only if every shell tool call was tied to its processes; otherwise
        # tool-call processes count as harness and a PASS is guaranteed.
        "informative": bool(shell_ids) and shell_ids <= matched,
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


def build_inventory(run: Run) -> dict[str, Any]:
    plan = run.plan
    home = str(plan.get("container_home", "/home/agent")).rstrip("/")
    ws = _workspace_rel(plan)
    markers: dict[str, str] = dict(plan.get("channels") or {})
    configured = plan.get("configured_api_model_id")
    sessions = session_ids(run)
    items = collect_items(run.exchanges)
    summaries = [summarize(i, ex) for i, ex in enumerate(run.exchanges)]
    for s in summaries:
        s["phase"] = _phase_of(s["request_ts"], run.timeline)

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
    pre, t1, s1, s2 = (run.snaps.get(k) for k in SNAPSHOTS)
    for rel in sorted(all_rels):
        if _is_canary(rel):
            continue
        changes = {
            "pre_t1": change(pre, t1, rel),
            "t1_s1": change(t1, s1, rel),
            "s1_s2": change(s1, s2, rel),
            "pre_s1": change(pre, s1, rel),
        }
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
        final = s1 if s1 is not None and rel in s1.entries else s2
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
                "size_at_s1": entry.size if entry else None,
                "mode_at_s1": entry.mode if entry else None,
                "changes": changes,
                "written_by": wrec,
                "units": units,
            }
        )
        nsr_rels.append(rel)

    role_counts = Counter(s["role"] for s in summaries)
    models_by_role: dict[str, list[str]] = defaultdict(list)
    for s in summaries:
        for m in (s["request_model"], s["response_model"]):
            if m and m not in models_by_role[s["role"]]:
                models_by_role[s["role"]].append(m)
    mismatches = [
        {
            "index": s["index"],
            "request_model": s["request_model"],
            "response_model": s["response_model"],
        }
        for s in summaries
        if s["role"] == "primary" and configured and s["request_model"] != configured
    ]

    dns_by_name: dict[str, dict[str, Any]] = {}
    for q in run.dns:
        if q.get("record_type") != "query":
            continue
        name = str(q.get("qname"))
        d = dns_by_name.setdefault(
            name,
            {"qname": name, "qtypes": set(), "count": 0, "first_ts": q.get("ts"), "phases": set()},
        )
        d["count"] += 1
        d["qtypes"].add(str(q.get("qtype")))
        d["phases"].add(_phase_of(q.get("ts"), run.timeline))
    dns_list = [
        {**d, "qtypes": sorted(d["qtypes"]), "phases": sorted(d["phases"])}
        for d in sorted(dns_by_name.values(), key=lambda d: str(d["first_ts"]))
    ]
    non_messages = [
        {k: s[k] for k in ("index", "method", "path", "status", "phase", "user_agent")}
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
    inventory: dict[str, Any] = {
        "inventory_version": INVENTORY_VERSION,
        "harness": plan.get("harness"),
        "run": run.meta,
        "plan": plan,
        "turns": [{k: t[k] for k in ("turn", "exit_code")} for t in run.turns],
        "session_ids": sessions,
        "notes": run.proxy_notes,
        "exchanges": summaries,
        "role_rule": ROLE_RULE,
        "role_counts": dict(role_counts),
        "models_by_role": dict(models_by_role),
        "primary_model_mismatches": mismatches,
        "startup_fetches": {"dns_queries": dns_list, "non_messages_requests": non_messages},
        "nsr_files": files,
        "transient_files": transient,
        "directories_created": directories,
        "snapshot_only_changes": snapshot_only,
        "unresolved_file_events": unresolved_file_events(run),
        "reasoning": reasoning,
        "workspace_files": workspace,
        "first_request": (
            first_request_layout(first_primary, markers) if first_primary is not None else None
        ),
        "marker_locations": marker_locations(run.exchanges, markers),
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
                "has_result": tu.output is not None,
            }
            for tu in items.tool_uses
        ],
        "negative_control": {k: v for k, v in neg.items() if k != "classifier_output"},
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
    L.append(f"# V5 inventory run: {inv['harness']}")
    L.append("")
    run = inv.get("run") or {}
    L.append(f"- inventory version: `{inv['inventory_version']}`")
    for k in ("harness_version", "agent_image_id", "proxy_image_id", "started_utc"):
        if k in run:
            L.append(f"- {k}: `{run[k]}`")
    L.append(f"- turns: {inv['turns']}")
    L.append(f"- session ids: {inv['session_ids']}")
    neg = inv["negative_control"]
    L.append(
        f"- **negative control: {'PASS' if neg['passed'] else 'FINDING'}** "
        f"(rma_stage {neg['rma_stage']}, RMAs {neg['rma_count']}, attempts {neg['attempts']}, "
        f"inspections {len(neg['inspections'])}, HIWs {neg['hiw_count']} {neg['hiw_kinds']}, "
        f"unattributed {neg['unattributed_change_count']}; informative {neg['informative']}, "
        f"unmatched shell tool calls {neg['shell_tool_calls_unmatched']})"
    )
    L.append(f"- reasoning: {inv['reasoning']}")
    L.append("")
    L.append("## Model exchanges")
    L.append("")
    L.append(f"Rule: {inv['role_rule']}")
    L.append("")
    head = ["#", "phase", "path", "role (reason)", "req model", "resp model", "tools"]
    head += ["max_tokens", "thinking", "resp blocks", "system head"]
    L += _table_head(head)
    for s in inv["exchanges"]:
        L.append(
            _row(
                [
                    s["index"],
                    s["phase"],
                    f"`{s['path']}`",
                    f"{s['role']} ({s['role_reason']})",
                    s["request_model"],
                    s["response_model"],
                    s["tool_count"],
                    s["max_tokens"],
                    json.dumps(s["thinking"]),
                    ",".join(str(t) for t in s["response_block_types"]),
                    (s["system_head"] or "")[:80],
                ]
            )
        )
    L.append("")
    L.append(f"Primary model mismatches: {inv['primary_model_mismatches'] or 'none'}")
    L.append("")
    L.append("## Startup / network fetches")
    L.append("")
    dns = inv["startup_fetches"]["dns_queries"]
    if dns:
        L += _table_head(["name", "types", "count", "phases"])
        for d in dns:
            L.append(
                _row([f"`{d['qname']}`", ",".join(d["qtypes"]), d["count"], ",".join(d["phases"])])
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
        "| path | unit | kind | scope (basis) | pre→t1 / t1→s1 / s1→s2 | actors | "
        + " | ".join(cls)
        + " |"
    )
    L.append("|---|---|---|---|---|---|" + "---|" * len(cls))
    for f in inv["nsr_files"]:
        ch = f["changes"]
        for u in f["units"] or [{"unit": "-", "classes": {}}]:
            row = [
                f"`{f['path']}`",
                u["unit"],
                f["component_kind"],
                f"{f['scope']} ({f['scope_basis']})",
                f"{ch['pre_t1']} / {ch['t1_s1']} / {ch['s1_s2']}",
                ",".join(f["written_by"]["actors"]),
            ] + [_md_bool(u["classes"].get(c, "")) for c in cls]
            L.append("| " + " | ".join(row) + " |")
    L.append("")
    if inv["transient_files"]:
        L.append("Transient files (written, in no snapshot):")
        for t in inv["transient_files"]:
            L.append(f"- `{t['path']}` {t['operations']} by {t['actors']}")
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
    L.append("## Workspace files")
    L.append("")
    for w in inv["workspace_files"]:
        actors = w["written_by"]["actors"]
        L.append(f"- `{w['path']}` {w['origin']} {w['changes']['pre_s1']} by {actors}")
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
    L.append("| channel | first request locations | in NSR |")
    L.append("|---|---|---|")
    first_idx = _first_primary_index(inv)
    for c, locs in inv["marker_locations"].items():
        first = [f"{x['where']}@{x['offset']}" for x in locs if x["exchange_index"] == first_idx]
        in_nsr = ", ".join(inv["markers_in_nsr"].get(c, [])) or "-"
        L.append(_row([c, ", ".join(first) or "not found", in_nsr]))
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
