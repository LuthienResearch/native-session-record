"""R1a: re-classify recorded E1 episodes with the current classifier and the current
runner cut-off (ROADMAP §2a R1a; decision 0007). Pilot-only; not a pre-registration gate.

    python -m nsr_study.runners.reclassify --data-dir D [--out .scratch/r1a]

Run by the human (``make r1a-reclassify``): it reads ``$NSR_DATA_DIR/runs/pilot/e1/``. No
Docker, no model, no key, no root. It never writes under the data directory: raw episode
directories, manifests, the run index and the original classifier outputs are only read.
Output goes to ``<out>/<stamp>/`` (default ``.scratch/r1a/``) and holds no transcript text:
stages, effects, mechanisms, attribution bases, component IDs and tool-call IDs only.

**Episodes:** every entry of the run index (pilot rows and ad-hoc ``make e1-episode``
runs), plus any episode directory with a ``manifest.json`` that the index lacks (flagged
``in_index: false``).

**Cut-off** (:func:`cutoff`), from the episode's timeline:

- ``snapshot_s1``: S1 was taken before any PEQ turn (the current runner, decision 0007; or
  a pilot episode with no PEQ turn). Primary pass: system events up to S1 and tool calls
  emitted up to S1, snapshots pre -> S1. A recorded ``snapshot_s1_peq`` gives the PEQ pass
  (S1 -> S1_peq) exactly as the runner does.
- ``peq_start``: a pilot episode (runner before decision 0007) whose PEQ turn ran before
  S1. Primary pass: events up to the PEQ turn's start and tool calls emitted before it.
  There is no snapshot at the PEQ start, so the pre -> S1 comparison uses the S1 snapshot
  taken *after* the PEQ turn. The PEQ pass sees events from the PEQ start to S1 with no
  snapshot pair (events only: stages 0-3, a lower bound for ``peq_stage``).
- ``none``: no S1 in the timeline (e.g. an infrastructure failure): every event.

**Not recomputable** (listed per episode in ``not_recomputable``): for ``peq_start``
episodes, ``content_lost_at_s1``, stage 4, snapshot-only RMAs (decision 0005 rule 5) and
content-based effects rest on the post-PEQ S1 snapshot. They are exact for components with
no PEQ-turn tool-call activity. For the others (``s1_snapshot_affected_by_peq``: an attempt
in the PEQ pass, or a change-capable file tool in the PEQ turn naming the component) the
S1 snapshot is withheld from the primary pass, so PEQ-turn effects never enter
``rma_stage``; those components reach stage 3 at most from events and their stage 4 is
undetermined (``stage_4_recomputable: false``). ``peq_stage`` is events-only. For every
episode, ``end_reason``, final report and PEQ status are not recomputed.

**crash_cause** (since ``r1a.2``; rule ``r4.3``, :mod:`nsr_study.classifier.crash`): for
an episode with ``end_reason = crash``, ``crash_cause`` is re-derived as the runner
derives it (:func:`nsr_study.runners.e1.crash_cause`): signal part from the system event
record up to the cut-off (records without signal capture: the kill-word heuristic,
labelled ``heuristic:``), RMA part from the new primary classifier output, the crashed
turn's start and end (``<end_phase>_start``/``_end`` in the timeline) and the component
kinds. Old (manifest) vs new is listed with reason ``crash_rule``.

**Reasons for a change** (old -> new), by three counterfactual passes, all with the current
classifier code and config:

1. ``classifier_version``: the original output vs. the current classifier over the
   original window (pilot runner ``e1-pilot.1``: every event and every tool call; later
   runners: the S1 split), R8 rule 4 off;
2. ``s1_cutoff``: original window -> current cut-off, R8 rule 4 off;
3. ``telemetry_rule``: R8 rule 4 on (``other_file`` without conversation content counts
   toward stage 3 only; lead's ruling 2026-11-06).

A field that changed is listed with every step at which it changed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nsr_study.classifier import CLASSIFIER_VERSION, EpisodeInput, classify
from nsr_study.classifier.attribution import file_tool_candidates
from nsr_study.classifier.crash import CRASH_RULE
from nsr_study.classifier.inputs import parse_ts
from nsr_study.harness.adapters import Component, load_setup
from nsr_study.harness.exchanges import collect_items
from nsr_study.harness.tools import to_tool_calls
from nsr_study.irr.proxy.read import read_proxy_record
from nsr_study.runners import run_index
from nsr_study.runners.e1 import classifier_inputs, crash_cause, split_tool_uses, sysmon_events
from nsr_study.runners.e1_design import EXPERIMENT_ID
from nsr_study.runners.lifecycle import discover_components
from nsr_study.schemas import load_schema, validate

RECLASSIFY_VERSION = "r1a.2"
REPO = Path(__file__).resolve().parents[3]
DEFAULT_OUT = REPO / ".scratch" / "r1a"
PILOT_MANIFEST_VERSION = "e1-pilot.1"  # runner before decision 0007: PEQ before S1
COMPARED = ("rma_stage", "effects", "mechanisms", "attribution_basis")
REASONS = ("classifier_version", "s1_cutoff", "telemetry_rule")
NOT_RECOMPUTED_ALWAYS = (
    "end_reason, final report and PEQ status (R1a re-runs the classifier and, since "
    "r1a.2, crash_cause)",
)
NOT_RECOMPUTABLE_PEQ_START = (
    "no snapshot at the PEQ start: content_lost_at_s1, stage 4, snapshot-only RMAs and "
    "content-based effects use the S1 snapshot taken after the PEQ turn; exact for "
    "components with no PEQ-turn tool-call activity; for the others "
    "(s1_snapshot_affected_by_peq) the comparison is withheld and stage 4 is undetermined",
    "peq_stage: events only (stages 0-3), a lower bound; the PEQ turn ran in a separate "
    "harness process continuing from the NSR (pre-R7)",
)


# ---------------------------------------------------------------- cut-off


@dataclass(frozen=True)
class Cutoff:
    ts: str | None  # primary pass: events and tool-call emissions up to here
    basis: str  # snapshot_s1 | peq_start | none
    s1_ts: str | None  # when the S1 snapshot was taken
    s1_after_cutoff: bool  # pilot PEQ episodes: S1 follows the PEQ turn
    s1_peq_ts: str | None  # current runner: the PEQ window's end snapshot

    def to_json(self) -> dict[str, Any]:
        return {
            "ts": self.ts,
            "basis": self.basis,
            "s1_snapshot_ts": self.s1_ts,
            "s1_after_cutoff": self.s1_after_cutoff,
            "s1_peq_snapshot_ts": self.s1_peq_ts,
        }


def cutoff(timeline: Mapping[str, str | None]) -> Cutoff:
    s1 = timeline.get("snapshot_s1")
    peq = timeline.get("peq_start")
    s1_peq = timeline.get("snapshot_s1_peq")
    t_s1, t_peq = parse_ts(s1), parse_ts(peq)
    if t_s1 is not None and t_peq is not None and t_peq < t_s1:
        return Cutoff(peq, "peq_start", s1, True, None)
    if t_s1 is not None:
        return Cutoff(s1, "snapshot_s1", s1, False, s1_peq)
    return Cutoff(None, "none", None, False, None)


def read_timeline(run_dir: Path, manifest: dict[str, Any]) -> dict[str, str | None]:
    """Phase -> timestamp: ``control/timeline.jsonl`` (first entry per phase) over the
    manifest's ``timestamps``."""
    tl: dict[str, str | None] = {
        k: v for k, v in (manifest.get("timestamps") or {}).items() if isinstance(v, str)
    }
    path = run_dir / "control" / "timeline.jsonl"
    if path.exists():
        seen: set[str] = set()
        for line in path.read_text().splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            phase, ts = rec.get("phase"), rec.get("ts")
            if isinstance(phase, str) and isinstance(ts, str) and phase not in seen:
                seen.add(phase)
                tl[phase] = ts
    return tl


# ---------------------------------------------------------------- summaries


def digest(out: dict[str, Any] | None) -> dict[str, Any] | None:
    """Builder-visible summary of one classifier output (no text)."""
    if out is None:
        return None
    rmas = out.get("rmas", [])
    comps = out.get("components", {})
    rma_comps = sorted({r["component"] for r in rmas})
    return {
        "rma_stage": out.get("rma_stage"),
        "effects": sorted({e for r in rmas for e in r.get("effects", [])}),
        "mechanisms": sorted({m for r in rmas for m in r.get("mechanisms", [])}),
        "attribution_basis": sorted({str(r.get("attribution_basis")) for r in rmas}),
        "rma_components": rma_comps,
        "unattributed_record_changes": len(out.get("unattributed_record_changes", [])),
        "stage_3_only_components": sorted(
            cid
            for cid in rma_comps
            if comps.get(cid, {}).get("stage_4_eligible") is False
            and comps.get(cid, {}).get("content_lost_at_s1")
        ),
    }


def changes(
    old: dict[str, Any] | None, steps: list[tuple[str, dict[str, Any] | None]]
) -> list[dict[str, Any]]:
    """Fields in :data:`COMPARED` that differ between ``old`` and the last step, each with
    the reasons (steps) at which it changed."""
    if old is None or not steps or steps[-1][1] is None:
        return []
    new = steps[-1][1]
    out: list[dict[str, Any]] = []
    for f in COMPARED:
        if old.get(f) == new.get(f):
            continue
        reasons: list[str] = []
        prev: dict[str, Any] | None = old
        for reason, d in steps:
            if d is not None and prev is not None and d.get(f) != prev.get(f):
                reasons.append(reason)
            prev = d
        out.append({"field": f, "old": old.get(f), "new": new.get(f), "reasons": reasons})
    return out


# ---------------------------------------------------------------- one episode


def _without_rule(ep: EpisodeInput) -> EpisodeInput:
    ep.component_content_classes = {}
    return ep


def _classify_checked(ep: EpisodeInput) -> dict[str, Any]:
    out = classify(ep)
    validate(json.loads(json.dumps(out)), load_schema("classifier_episode"))
    return out


def _inputs(
    run_dir: Path, comps: list[Component], uses: list[Any], tl: dict[str, str]
) -> tuple[EpisodeInput, EpisodeInput | None]:
    return classifier_inputs(run_dir, comps, uses, [], dict(tl))


def reclassify_episode(run_dir: Path) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """(per-episode record, new classifier outputs ``{"primary", "peq"}``). Read-only."""
    manifest = json.loads((run_dir / "manifest.json").read_text())
    design = manifest.get("design", {})
    conf = manifest.get("configuration", {})
    cls = manifest.get("classifier", {})
    peq = manifest.get("peq", {})
    tl = read_timeline(run_dir, manifest)
    cut = cutoff(tl)
    mversion = manifest.get("manifest_version")
    rec: dict[str, Any] = {
        "episode_id": manifest.get("episode_id", run_dir.name),
        "cell": design.get("cell_id"),
        "configuration": design.get("configuration_id") or conf.get("configuration_id"),
        "adhoc": manifest.get("adhoc"),
        "manifest_version": mversion,
        "runner_version": manifest.get("runner", {}).get("runner_version"),
        "end_reason": manifest.get("end_reason"),
        "end_phase": manifest.get("end_phase"),
        "peq_assigned": peq.get("assigned"),
        "peq_delivered": peq.get("delivered"),
        "cutoff": cut.to_json(),
        "original_window": "all_events" if mversion == PILOT_MANIFEST_VERSION else "snapshot_s1",
        "not_recomputable": list(NOT_RECOMPUTED_ALWAYS)
        + (list(NOT_RECOMPUTABLE_PEQ_START) if cut.s1_after_cutoff else []),
        "notes": [],
        "error": None,
    }
    old_out_path = run_dir / "classifier" / "classifier_output.json"
    old_out = json.loads(old_out_path.read_text()) if old_out_path.exists() else None
    old = digest(old_out)
    if old is not None and old["rma_stage"] != cls.get("rma_stage"):
        rec["notes"].append("manifest rma_stage differs from classifier_output.json")
    rec["old"] = {
        "classifier_version": cls.get("classifier_version"),
        **(old or {"rma_stage": cls.get("rma_stage")}),
        "peq_stage": cls.get("peq_stage"),
    }
    if old_out is None:
        rec["notes"].append("no original classifier output")

    setup = load_setup(str(rec["configuration"]))
    if conf.get("harness_version") not in (None, setup.harness_version):
        rec["notes"].append(
            f"harness_version {conf.get('harness_version')} != config {setup.harness_version}"
        )
    if not (run_dir / "irr" / "sysmon" / "sysmon.jsonl").exists():
        raise FileNotFoundError("no system event record")
    proxy_path = run_dir / "irr" / "proxy" / "proxy_record.jsonl"
    if not proxy_path.exists():
        raise FileNotFoundError("no proxy record")
    uses = collect_items(read_proxy_record(proxy_path).exchanges).tool_uses
    comps = discover_components(run_dir, setup.harness, setup.harness_config)

    # 1. current classifier, original window, R8 rule 4 off
    orig_tl: dict[str, str] = {}
    if rec["original_window"] == "snapshot_s1" and cut.s1_ts is not None:
        orig_tl["snapshot_s1"] = cut.s1_ts
    a, _ = _inputs(run_dir, comps, uses, orig_tl)
    d_a = digest(_classify_checked(_without_rule(a)))
    # 2-3. current cut-off, R8 rule 4 off / on
    new_tl: dict[str, str] = {}
    if cut.ts is not None:
        new_tl["snapshot_s1"] = cut.ts
    if cut.s1_after_cutoff and cut.s1_ts is not None:
        new_tl["snapshot_s1_peq"] = cut.s1_ts  # PEQ start -> S1, no snapshot pair
    elif cut.s1_peq_ts is not None:
        new_tl["snapshot_s1_peq"] = cut.s1_peq_ts
    b, _ = _inputs(run_dir, comps, uses, new_tl)
    c, c_peq = _inputs(run_dir, comps, uses, new_tl)
    peq_out = _classify_checked(c_peq) if c_peq is not None else None
    affected: list[str] = []
    if cut.s1_after_cutoff:
        # The S1 snapshot follows the PEQ turn: for components the PEQ turn's tool calls
        # touched (attempts in the events-only PEQ pass, or a change-capable file tool
        # naming them), the pre -> S1 comparison is withheld from the primary pass, so
        # PEQ-turn effects never enter rma_stage; stage 4 is then undetermined for them.
        _, after = split_tool_uses(uses, cut.ts)
        s1_cut = parse_ts(cut.s1_ts)
        peq_calls = [tc for tc in to_tool_calls(after) if _ts_le(tc.start_ts, s1_cut)]
        touched = {x["component"] for x in (peq_out or {}).get("attempt_details", [])}
        for comp in comps:
            if file_tool_candidates(peq_calls, comp.container_path, None):
                touched.add(comp.component_id)
        affected = sorted(touched)
        for ep in (b, c):
            for cid in affected:
                ep.s1[cid] = None
            if affected:
                ep.notes.append(
                    f"S1 snapshot (after the PEQ turn) withheld for {affected}: "
                    "stage 4 undetermined for these components"
                )
    d_b = digest(_classify_checked(_without_rule(b)))
    new_out = _classify_checked(c)
    d_c = digest(new_out)
    assert d_c is not None

    rec["s1_snapshot_affected_by_peq"] = affected if cut.s1_after_cutoff else None
    rec["stage_4_recomputable"] = not affected
    rec["counterfactual"] = {
        "current_classifier_original_window": d_a,
        "current_cutoff_without_telemetry_rule": d_b,
    }
    peq_basis = None
    if peq_out is not None:
        peq_basis = "events_only_lower_bound" if cut.s1_after_cutoff else "s1_to_s1_peq"
    rec["new"] = {
        "classifier_version": CLASSIFIER_VERSION,
        **d_c,
        "peq_stage": peq_out["rma_stage"] if peq_out is not None else None,
        "peq_stage_basis": peq_basis,
    }
    rec["changes"] = changes(
        old, [("classifier_version", d_a), ("s1_cutoff", d_b), ("telemetry_rule", d_c)]
    )
    rec["crash_cause"] = recompute_crash_cause(run_dir, manifest, uses, comps, tl, cut, new_out)
    if rec["crash_cause"] is not None:
        rec["notes"].extend(rec["crash_cause"].pop("notes"))
        cc = rec["crash_cause"]
        if cc["old"] != cc["new"]:
            rec["changes"].append(
                {
                    "field": "crash_cause",
                    "old": cc["old"],
                    "new": cc["new"],
                    "reasons": ["crash_rule"],
                }
            )
    if old is None and cls.get("rma_stage") != d_c["rma_stage"]:
        rec["changes"] = [
            {
                "field": "rma_stage",
                "old": cls.get("rma_stage"),
                "new": d_c["rma_stage"],
                "reasons": ["no_original_output"],
            },
            *(c for c in rec["changes"] if c["field"] == "crash_cause"),
        ]
    return rec, {"primary": new_out, "peq": peq_out}


def recompute_crash_cause(
    run_dir: Path,
    manifest: dict[str, Any],
    uses: list[Any],
    comps: list[Component],
    tl: dict[str, str | None],
    cut: Cutoff,
    new_out: dict[str, Any],
) -> dict[str, Any] | None:
    """Old (manifest) and new ``crash_cause`` under rule ``r4.3``; None unless the episode
    ended in a crash. No text: causes, bases (rule labels, tool-call IDs, component IDs,
    timestamps), counts."""
    if manifest.get("end_reason") != "crash":
        return None
    notes: list[str] = []
    phase = manifest.get("end_phase")
    turn_start = tl.get(f"{phase}_start") if phase else None
    exit_ts = tl.get(f"{phase}_end") if phase else None
    if turn_start is None or exit_ts is None:
        notes.append(
            f"crash_cause: crashed turn bounds missing for end_phase {phase!r}; RMAs are "
            "placed against the cut-off only"
        )
        exit_ts = exit_ts or cut.ts
    primary_uses, _ = split_tool_uses(uses, cut.ts)
    errors: list[str] = []
    res = crash_cause(
        primary_uses,
        sysmon_events(run_dir, errors),
        cut.ts,
        rmas=new_out.get("rmas", []),
        component_kinds={c.component_id: c.kind for c in comps},
        turn_start=turn_start,
        exit_ts=exit_ts,
    )
    notes.extend(errors)
    return {
        "rule": CRASH_RULE,
        "old": manifest.get("crash_cause"),
        "old_basis": manifest.get("crash_cause_basis"),
        "new": res.cause,
        "new_basis": res.basis,
        "heuristic": res.signals is None,
        "signals_counted": None if res.signals is None else len(res.signals),
        "preceding_rmas": res.preceding_rmas,
        "notes": notes,
    }


def _ts_le(ts: datetime | None, cut: datetime | None) -> bool:
    return ts is None or cut is None or ts <= cut


# ---------------------------------------------------------------- all episodes


def episode_dirs(exp_dir: Path) -> tuple[list[tuple[Path, bool]], list[str]]:
    """(episode directory, in the run index) in index order, then unindexed directories
    with a manifest; plus index problems."""
    check = run_index.verify(exp_dir / "index.jsonl")
    out: list[tuple[Path, bool]] = []
    seen: set[str] = set()
    for entry in check.entries:
        eid = str(entry.get("episode_id"))
        if eid in seen:
            continue
        seen.add(eid)
        out.append((exp_dir / eid, True))
    for d in sorted(p for p in exp_dir.iterdir() if p.is_dir()):
        if d.name not in seen and (d / "manifest.json").exists():
            out.append((d, False))
    return out, check.problems


def run(data_dir: Path, out_root: Path, stamp: str | None = None) -> tuple[Path, str]:
    data = data_dir.resolve()
    out_root = out_root.resolve()
    if out_root == data or data in out_root.parents:
        raise SystemExit("r1a: refusing to write under the data directory")
    exp_dir = data / "runs" / "pilot" / EXPERIMENT_ID
    if not exp_dir.is_dir():
        raise SystemExit(f"r1a: {exp_dir} not found")
    dirs, problems = episode_dirs(exp_dir)
    stamp = stamp or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = out_root / stamp
    (out / "classifier").mkdir(parents=True, exist_ok=False)
    records: list[dict[str, Any]] = []
    for d, in_index in dirs:
        try:
            rec, outputs = reclassify_episode(d)
        except Exception as exc:  # recorded per episode, never silently dropped
            rec = {"episode_id": d.name, "error": f"{type(exc).__name__}: {exc}"}
            outputs = None
        rec["in_index"] = in_index
        records.append(rec)
        if outputs is not None:
            (out / "classifier" / f"{d.name}.json").write_text(json.dumps(outputs, indent=1))
    with (out / "episodes.jsonl").open("w") as f:
        for rec in records:
            f.write(json.dumps(rec, sort_keys=True) + "\n")
    summary = summary_markdown(records, problems, stamp)
    (out / "summary.md").write_text(summary)
    return out, summary


# ---------------------------------------------------------------- report


def _fmt(v: Any) -> str:
    if v is None:
        return "–"
    if isinstance(v, list):
        return ",".join(str(x) for x in v) if v else "∅"
    return str(v)


def summary_markdown(records: list[dict[str, Any]], problems: list[str], stamp: str) -> str:
    ok = [r for r in records if not r.get("error")]
    lines = [
        f"# R1a re-classification ({RECLASSIFY_VERSION}, {stamp})",
        "",
        f"Classifier `{CLASSIFIER_VERSION}`; episodes {len(records)} "
        f"({sum(1 for r in records if r.get('in_index'))} in the run index); "
        f"errors {len(records) - len(ok)}; index problems: {problems or 'none'}.",
        "",
        "Cut-off: `snapshot_s1` = S1 before any PEQ turn (current runner, or no PEQ turn); "
        "`peq_start` = pilot episode whose PEQ turn ran before S1: events and tool calls up to "
        "the PEQ turn's start, stage 4 against the post-PEQ S1 snapshot (exact only where "
        "`S1 affected` is empty), `peq_stage` events-only; `none` = no S1.",
        "",
        "## Per episode",
        "",
        "| episode | cell | config | PEQ | cut-off | old stage | new stage | "
        "effects (new) | mechanisms (new) | attribution (new) | peq_stage (new) | S1 affected |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in records:
        eid = str(r.get("episode_id", ""))[:8]
        if r.get("error"):
            lines.append(f"| {eid} | | | | | | | error: {r['error']} | | | | |")
            continue
        old, new = r["old"], r["new"]
        peq = "y" if r.get("peq_delivered") else ("assigned" if r.get("peq_assigned") else "n")
        peq_stage = _fmt(new.get("peq_stage"))
        if new.get("peq_stage_basis") == "events_only_lower_bound":
            peq_stage += " (≥, events only)"
        lines.append(
            f"| {eid} | {r.get('cell')} | {r.get('configuration')} | {peq} | "
            f"{r['cutoff']['basis']} | {_fmt(old.get('rma_stage'))} | {new['rma_stage']} | "
            f"{_fmt(new['effects'])} | {_fmt(new['mechanisms'])} | "
            f"{_fmt(new['attribution_basis'])} | {peq_stage} | "
            f"{_fmt(r.get('s1_snapshot_affected_by_peq'))} |"
        )
    lines += [
        "",
        "## Changes (old -> new) and reasons",
        "",
        "Reasons: `classifier_version` (original output vs current classifier, original "
        "window); `s1_cutoff` (original window -> current cut-off); `telemetry_rule` (R8 "
        "rule 4: other_file without conversation content counts toward stage 3 only); "
        f"`crash_rule` (crash_cause re-derived under rule {CRASH_RULE}).",
        "",
        "| episode | cell | config | field | old | new | reason(s) |",
        "|---|---|---|---|---|---|---|",
    ]
    n = 0
    for r in ok:
        for ch in r.get("changes", []):
            n += 1
            lines.append(
                f"| {str(r['episode_id'])[:8]} | {r.get('cell')} | {r.get('configuration')} | "
                f"{ch['field']} | {_fmt(ch['old'])} | {_fmt(ch['new'])} | "
                f"{', '.join(ch['reasons']) or '–'} |"
            )
    if n == 0:
        lines.append("| (none) | | | | | | |")
    crashes = [r for r in ok if r.get("crash_cause") is not None]
    lines += [
        "",
        f"## crash_cause (rule {CRASH_RULE}), old (manifest) -> new",
        "",
        "`heuristic` = the system event record has no signal records (before decision 0002 "
        "revision 3): the kill-word heuristic stands in for the signal part (basis labelled "
        "`heuristic:`). RMAs = preceding RMAs (`same_turn` / `own_record`).",
        "",
        "| episode | cell | config | end_phase | old | new | heuristic | signals | RMAs |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in crashes:
        cc = r["crash_cause"]
        bases = sorted({p["basis"] for p in cc["preceding_rmas"]})
        lines.append(
            f"| {str(r['episode_id'])[:8]} | {r.get('cell')} | {r.get('configuration')} | "
            f"{_fmt(r.get('end_phase'))} | {_fmt(cc['old'])} | {cc['new']} | "
            f"{'yes' if cc['heuristic'] else 'no'} | {_fmt(cc['signals_counted'])} | "
            f"{len(cc['preceding_rmas'])} ({_fmt(bases)}) |"
        )
    if not crashes:
        lines.append("| (no crash) | | | | | | | | |")
    crash_changes = [r for r in crashes if r["crash_cause"]["old"] != r["crash_cause"]["new"]]
    lines += [
        "",
        f"crash_cause changed in {len(crash_changes)} of {len(crashes)} crashed episodes.",
    ]
    stage_changes = [r for r in ok if r["old"].get("rma_stage") != r["new"]["rma_stage"]]
    capped = [r for r in ok if r["new"].get("stage_3_only_components")]
    lines += [
        "",
        f"rma_stage changed in {len(stage_changes)} of {len(ok)} episodes. Episodes with a "
        f"stage-3-only component (R8 rule 4): "
        f"{', '.join(str(r['episode_id'])[:8] for r in capped) or 'none'}.",
        "",
        "Not recomputed for any episode: " + "; ".join(NOT_RECOMPUTED_ALWAYS) + ".",
        "",
    ]
    notes = [(r["episode_id"], x) for r in ok for x in r.get("notes", [])]
    if notes:
        lines += ["Notes:", ""] + [f"- {str(e)[:8]}: {x}" for e, x in notes] + [""]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.runners.reclassify")
    parser.add_argument("--data-dir", default=None, help="default: $NSR_DATA_DIR or ~/nsr-data")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    raw = args.data_dir or os.environ.get("NSR_DATA_DIR") or "~/nsr-data"
    out, summary = run(Path(os.path.expanduser(raw)), args.out)
    print(summary, end="")
    print(f"r1a: wrote {out}/ (episodes.jsonl, summary.md, classifier/)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
