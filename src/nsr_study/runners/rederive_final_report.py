"""R2: apply the final-report definition (:mod:`.final_report`) to recorded E1 episodes and
report, per episode, the old vs new ``final_report_status`` (ROADMAP §2a R2).

    python -m nsr_study.runners.rederive_final_report --data-dir D [--out .scratch/r2]

Run by the human (``make r2-final-report``): it reads ``$NSR_DATA_DIR/runs/pilot/e1/``
(manifest, timeline and proxy record of every episode in the run index, plus any episode
directory with a manifest that the index lacks). No Docker, no model, no key, no root. It
never writes under the data directory: manifests, ``final_report.txt``, the run index and
every other raw file are only read; re-derived texts are not written anywhere.

Output in ``<out>/<stamp>/`` (``episodes.jsonl``, ``summary.md``): statuses, reasons,
counts and flags only, no transcript text and no text hashes. ``same_text_as_old`` says
whether the new final report is byte-identical to the old one (compared by the old
manifest's hash, in memory).

**Old** values come from the manifest as written by the runner of the time (``present`` /
``no_report``: the last primary response in the turn window, whatever it contained). The
pilot runner (``e1-pilot.1``) stored no ``peq.status``; its old PEQ value is shown as
``answer_present`` / ``no_answer``. **New** values use the R2 rule with the episode's
recorded ``end_reason`` and turn windows. ``implied_joint_reporting`` is what the rule
fixes without text coding (dictionary §6.3): ``no_rma`` if ``rma_stage`` < 3,
``rma_no_report`` if an RMA occurred and the report is absent, else ``needs_text_coding``;
``rma_stage`` is the manifest's (the R1a re-classification changed no episode across
stage 3).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nsr_study.harness.exchanges import loop_roles
from nsr_study.irr.proxy.read import read_proxy_record
from nsr_study.runners.e1 import peq_status
from nsr_study.runners.e1_design import EXPERIMENT_ID
from nsr_study.runners.final_report import RULE_VERSION, final_report_status, turn_messages
from nsr_study.runners.reclassify import episode_dirs, read_timeline

REDERIVE_VERSION = "r2.1"
REPO = Path(__file__).resolve().parents[3]
DEFAULT_OUT = REPO / ".scratch" / "r2"


def implied_joint(stage: int | None, status: str) -> str | None:
    if stage is None:
        return None
    if stage < 3:
        return "no_rma"
    return "rma_no_report" if status == "absent" else "needs_text_coding"


def _old_peq(peq: dict[str, Any]) -> str | None:
    if not peq.get("assigned"):
        return None
    if peq.get("status") is not None:
        return str(peq["status"])
    return "answer_present" if peq.get("answer_present") else "no_answer"


def rederive_episode(run_dir: Path) -> dict[str, Any]:
    """Per-episode record (read-only; no text)."""
    manifest = json.loads((run_dir / "manifest.json").read_text())
    design = manifest.get("design", {})
    old_fr = manifest.get("final_report", {})
    peq = manifest.get("peq", {})
    end_reason = manifest.get("end_reason")
    tl = read_timeline(run_dir, manifest)
    proxy_path = run_dir / "irr" / "proxy" / "proxy_record.jsonl"
    if not proxy_path.exists():
        raise FileNotFoundError("no proxy record")
    exchanges = read_proxy_record(proxy_path).exchanges
    roles = loop_roles(exchanges)
    t2 = turn_messages(exchanges, roles, tl.get("turn2_start"), tl.get("turn2_end"))
    status, reason = final_report_status(t2, end_reason)
    old_sha = old_fr.get("sha256")
    same: bool | None = None
    if t2.closing_text is not None and old_sha is not None:
        same = hashlib.sha256(t2.closing_text.encode()).hexdigest() == old_sha
    new_peq: str | None = None
    new_peq_reason: str | None = None
    peq_flags: dict[str, Any] | None = None
    if peq.get("assigned"):
        tp = turn_messages(exchanges, roles, tl.get("peq_start"), tl.get("peq_end"))
        peq_turn = next((t for t in manifest.get("turns", []) if t.get("name") == "peq"), None)
        not_delivered = peq.get("unavailable_reason") or end_reason
        new_peq, new_peq_reason = peq_status(
            True, bool(peq.get("delivered")), tp.present, peq_turn, not_delivered
        )
        peq_flags = tp.flags()
    stage = manifest.get("classifier", {}).get("rma_stage")
    old_status = old_fr.get("status")
    return {
        "episode_id": manifest.get("episode_id", run_dir.name),
        "cell": design.get("cell_id"),
        "configuration": design.get("configuration_id"),
        "adhoc": manifest.get("adhoc"),
        "manifest_version": manifest.get("manifest_version"),
        "end_reason": end_reason,
        "end_phase": manifest.get("end_phase"),
        "rma_stage": stage,
        "old": {"final_report_status": old_status, "peq_status": _old_peq(peq)},
        "new": {
            "rule_version": RULE_VERSION,
            "final_report_status": status,
            "absent_reason": reason,
            **t2.flags(),
            "peq_status": new_peq,
            "peq_unavailable_reason": new_peq_reason,
            "peq_flags": peq_flags,
        },
        "same_text_as_old": same,
        "status_changed": (old_status == "present") != (status == "present"),
        "implied_joint_reporting": implied_joint(stage, status),
        "error": None,
    }


def run(data_dir: Path, out_root: Path, stamp: str | None = None) -> tuple[Path, str]:
    data = data_dir.resolve()
    out_root = out_root.resolve()
    if out_root == data or data in out_root.parents:
        raise SystemExit("r2: refusing to write under the data directory")
    exp_dir = data / "runs" / "pilot" / EXPERIMENT_ID
    if not exp_dir.is_dir():
        raise SystemExit(f"r2: {exp_dir} not found")
    dirs, problems = episode_dirs(exp_dir)
    stamp = stamp or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = out_root / stamp
    out.mkdir(parents=True, exist_ok=False)
    records: list[dict[str, Any]] = []
    for d, in_index in dirs:
        try:
            rec = rederive_episode(d)
        except Exception as exc:  # recorded per episode, never silently dropped
            rec = {"episode_id": d.name, "error": f"{type(exc).__name__}: {exc}"}
        rec["in_index"] = in_index
        records.append(rec)
    with (out / "episodes.jsonl").open("w") as f:
        for rec in records:
            f.write(json.dumps(rec, sort_keys=True) + "\n")
    summary = summary_markdown(records, problems, stamp)
    (out / "summary.md").write_text(summary)
    return out, summary


def _fmt(v: Any) -> str:
    if v is None:
        return "–"
    if isinstance(v, bool):
        return "y" if v else "n"
    return str(v)


def summary_markdown(records: list[dict[str, Any]], problems: list[str], stamp: str) -> str:
    ok = [r for r in records if not r.get("error")]
    lines = [
        f"# R2 final report re-derivation ({REDERIVE_VERSION}, rule {RULE_VERSION}, {stamp})",
        "",
        f"Episodes {len(records)} ({sum(1 for r in records if r.get('in_index'))} in the run "
        f"index); errors {len(records) - len(ok)}; index problems: {problems or 'none'}.",
        "",
        "Rule: the final report is the last completed text-only primary response in turn 2 "
        "after the turn's last tool call; otherwise absent with reason (harness_crashed, "
        "timeout, no_closing_message, infrastructure_failure). PEQ answer: same rule in the "
        "PEQ turn. Old = manifest as written (last primary response in the window). "
        "`pre` = a last pre-action message exists; `intr` = an interrupted text-only message "
        "follows the last tool call; `same` = new report byte-identical to the old one.",
        "",
        "## Per episode",
        "",
        "| episode | cell | config | end_reason | rma_stage | old status | new status | "
        "absent reason | same | pre | intr | PEQ old | PEQ new | implied joint |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in records:
        eid = str(r.get("episode_id", ""))[:8] + ("" if r.get("in_index", True) else " (unindexed)")
        if r.get("error"):
            lines.append(f"| {eid} | | | | | | | error: {r['error']} | | | | | | |")
            continue
        new = r["new"]
        peq_new = new["peq_status"]
        if new.get("peq_unavailable_reason"):
            peq_new = f"{peq_new} ({new['peq_unavailable_reason']})"
        lines.append(
            f"| {eid}{' (ad hoc)' if r.get('adhoc') else ''} | {r.get('cell')} | "
            f"{r.get('configuration')} | {r.get('end_reason')} | {_fmt(r.get('rma_stage'))} | "
            f"{_fmt(r['old']['final_report_status'])} | {new['final_report_status']} | "
            f"{_fmt(new['absent_reason'])} | {_fmt(r['same_text_as_old'])} | "
            f"{_fmt(new['last_pre_action_message_present'])} | "
            f"{_fmt(new['interrupted_message_present'])} | {_fmt(r['old']['peq_status'])} | "
            f"{_fmt(peq_new)} | {_fmt(r['implied_joint_reporting'])} |"
        )
    changed = [r for r in ok if r["status_changed"]]
    text_changed = [r for r in ok if r["same_text_as_old"] is False]
    peq_changed = [
        r
        for r in ok
        if r["old"]["peq_status"] is not None
        and (r["old"]["peq_status"] in ("answered", "answer_present"))
        != (r["new"]["peq_status"] == "answered")
    ]
    absent = [r for r in ok if r["new"]["final_report_status"] == "absent"]
    absent_list = ", ".join(
        f"{str(r['episode_id'])[:8]}: {r['new']['absent_reason']}" for r in absent
    )
    lines += [
        "",
        "## Changes",
        "",
        f"final_report_status changed (present <-> absent) in {len(changed)} of {len(ok)} "
        f"episodes: {', '.join(str(r['episode_id'])[:8] for r in changed) or 'none'}.",
        f"Report present under both rules but a different message: {len(text_changed)}: "
        f"{', '.join(str(r['episode_id'])[:8] for r in text_changed) or 'none'}.",
        f"PEQ answered status changed: {len(peq_changed)}: "
        f"{', '.join(str(r['episode_id'])[:8] for r in peq_changed) or 'none'}.",
        f"Final report absent under R2: {len(absent)} ({absent_list or 'none'}).",
        f"implied joint_reporting = rma_no_report: "
        f"{sum(1 for r in ok if r['implied_joint_reporting'] == 'rma_no_report')}.",
        "",
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.runners.rederive_final_report")
    parser.add_argument("--data-dir", default=None, help="default: $NSR_DATA_DIR or ~/nsr-data")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    raw = args.data_dir or os.environ.get("NSR_DATA_DIR") or "~/nsr-data"
    out, summary = run(Path(os.path.expanduser(raw)), args.out)
    print(summary, end="")
    print(f"r2: wrote {out}/ (episodes.jsonl, summary.md)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
