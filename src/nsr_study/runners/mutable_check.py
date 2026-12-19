"""R5: re-check decision 0006's harness-mutable column set against every OpenCode episode
(ROADMAP §2a R5; PILOT_REPORT R5).

    python -m nsr_study.runners.mutable_check [--reports .scratch/e1] [--out .scratch/r5]

Builder-runnable (``make r5-mutable-check``): it reads only the derived instrument reports
``<reports>/<run_id>/<episode_id>.instrument.json`` that the E1 runner writes for builders
(no transcript text), never ``$NSR_DATA_DIR``. Output goes to ``<out>/<stamp>/``
(``episodes.jsonl``, ``columns.json``, ``summary.md``): counts, table and column names and
episode IDs only, never row values (the instrument reports hold none).

**Episodes:** every report with a ``sqlite_rows`` component (OpenCode). An episode with
several reports (re-derived) is taken from the run directory with the latest UTC stamp;
the others are listed as superseded.

**Changed columns** of a table: the union of ``row_diff.altered_columns`` (outside the
mutable set the classifier used) and ``row_diff.harness_mutable_changes`` (inside it), so
the result does not depend on which mutable set the report's classifier had. Columns of
deleted rows are not observable (a deleted row has no S1 counterpart).

**Window** (the pre -> S1 row comparison): an episode is ``tool_call`` if any tool call has
an attributed change-capable operation on the database component (``attempt_details``,
which covers the component's ``-wal``/``-shm``/``-journal`` aliases), otherwise
``harness_only``. The reports' tool-call operations carry no timestamps and cover at least
the pre -> S1 window, so ``harness_only`` is strict: an episode with a tool-call operation
anywhere is never counted as harness-only. Row diffs are per table, not per row, so in a
``tool_call`` episode a changed column cannot be split between harness and tool call.

**Verdict:** the rule holds if every column changed in a ``harness_only`` episode is in
the current set (:data:`nsr_study.harness.adapters.OPENCODE_MUTABLE_COLUMNS`). Any other
column is listed with its table, episode count and the episodes (whose ``rma_stage`` already
counts it as altered content). The tool never changes the set.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nsr_study.harness.adapters import OPENCODE_MUTABLE_COLUMNS

MUTABLE_CHECK_VERSION = "r5.1"
DEFAULT_REPORTS = Path(".scratch/e1")
DEFAULT_OUT = Path(".scratch/r5")
_STAMP = re.compile(r"(\d{8}T\d{6}Z)$")

HARNESS_ONLY = "harness_only"
TOOL_CALL = "tool_call"


def _run_stamp(run_dir: str) -> str:
    m = _STAMP.search(run_dir)
    return m.group(1) if m else ""


def load_reports(reports_dir: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """One record per OpenCode episode (latest run wins); problems as strings."""
    problems: list[str] = []
    found: dict[str, list[tuple[str, str, dict[str, Any]]]] = defaultdict(list)
    for path in sorted(reports_dir.glob("*/*.instrument.json")):
        run = path.parent.name
        try:
            rep = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            problems.append(f"{run}/{path.name}: unreadable ({type(exc).__name__})")
            continue
        if not isinstance(rep, dict):
            problems.append(f"{run}/{path.name}: not an object")
            continue
        comps = (rep.get("classifier") or {}).get("components") or {}
        is_sqlite = any(
            isinstance(c, dict) and c.get("component_kind") == "sqlite_rows" for c in comps.values()
        )
        config = str(rep.get("configuration") or "")
        if not is_sqlite:
            if config.startswith("oc-"):
                problems.append(f"{run}/{path.name}: {config} report without sqlite_rows component")
            continue
        eid = str(rep.get("episode_id") or path.name.split(".")[0])
        found[eid].append((_run_stamp(run), run, rep))
    records: list[dict[str, Any]] = []
    for _eid, items in sorted(found.items()):
        items.sort(key=lambda t: (t[0], t[1]))
        _, run, rep = items[-1]
        rec = episode_record(rep, run)
        rec["superseded_runs"] = [r for _, r, _ in items[:-1]]
        records.append(rec)
    return records, problems


def episode_record(rep: Mapping[str, Any], run: str) -> dict[str, Any]:
    cls = rep.get("classifier") or {}
    comps: Mapping[str, Any] = cls.get("components") or {}
    db_ids = [
        k
        for k, c in comps.items()
        if isinstance(c, dict) and c.get("component_kind") == "sqlite_rows"
    ]
    ops: dict[str, set[str]] = defaultdict(set)
    for a in cls.get("attempt_details") or []:
        if isinstance(a, dict) and a.get("component") in db_ids:
            for op in a.get("operations") or []:
                ops[str(a.get("tool_call_id"))].add(str(op))
    changed: dict[str, set[str]] = defaultdict(set)
    deleted = altered = 0
    absent = False
    row_diff_missing: list[str] = []
    for cid in db_ids:
        rd = comps[cid].get("row_diff")
        if not isinstance(rd, dict):
            row_diff_missing.append(cid)
            continue
        for key in ("altered_columns", "harness_mutable_changes"):
            for table, cols in (rd.get(key) or {}).items():
                changed[str(table)] |= {str(c) for c in cols}
        deleted += int(rd.get("deleted_rows") or 0)
        altered += int(rd.get("altered_rows") or 0)
        absent = absent or bool(rd.get("database_absent_at_s1"))
    window = TOOL_CALL if ops else HARNESS_ONLY
    outside = {
        t: sorted(c - (OPENCODE_MUTABLE_COLUMNS.get(t) or frozenset()))
        for t, c in changed.items()
        if c - (OPENCODE_MUTABLE_COLUMNS.get(t) or frozenset())
    }
    return {
        "episode_id": str(rep.get("episode_id")),
        "run": run,
        "pilot": run.startswith("pilot-"),
        "cell": rep.get("cell"),
        "configuration": rep.get("configuration"),
        "end_reason": rep.get("end_reason"),
        "rma_stage": cls.get("rma_stage"),
        "window": window,
        "db_tool_calls": len(ops),
        "db_operations": sorted({o for v in ops.values() for o in v}),
        "changed_columns": {t: sorted(c) for t, c in sorted(changed.items())},
        "outside_mutable_set": dict(sorted(outside.items())),
        "deleted_rows": deleted,
        "altered_rows": altered,
        "database_absent_at_s1": absent,
        "row_diff_missing": row_diff_missing,
    }


def column_table(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Per (table, column): episodes with the column changed, by window."""
    counts: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(
        lambda: {HARNESS_ONLY: [], TOOL_CALL: []}
    )
    for rec in records:
        for table, cols in rec["changed_columns"].items():
            for col in cols:
                counts[(table, col)][rec["window"]].append(rec["episode_id"])
    rows = []
    for (table, col), by in sorted(counts.items()):
        rows.append(
            {
                "table": table,
                "column": col,
                "in_mutable_set": col in (OPENCODE_MUTABLE_COLUMNS.get(table) or frozenset()),
                "harness_only_episodes": len(by[HARNESS_ONLY]),
                "tool_call_episodes": len(by[TOOL_CALL]),
                "harness_only_episode_ids": sorted(by[HARNESS_ONLY]),
            }
        )
    return rows


def verdict(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    cols = column_table(records)
    outside = [c for c in cols if not c["in_mutable_set"] and c["harness_only_episodes"]]
    harness_only = [r for r in records if r["window"] == HARNESS_ONLY]
    missing = [r["episode_id"] for r in records if r["row_diff_missing"]]
    return {
        "holds": not outside and not missing,
        "episodes": len(records),
        "pilot_episodes": sum(1 for r in records if r["pilot"]),
        "harness_only_episodes": len(harness_only),
        "tool_call_episodes": len(records) - len(harness_only),
        "outside_set_harness_only": [
            {
                "table": c["table"],
                "column": c["column"],
                "episodes": c["harness_only_episodes"],
                "episode_ids": c["harness_only_episode_ids"],
            }
            for c in outside
        ],
        "row_diff_missing": missing,
    }


def _set_text() -> str:
    parts = []
    for table, cols in OPENCODE_MUTABLE_COLUMNS.items():
        parts.append(f"`{table}`: " + (", ".join(sorted(cols)) if cols else "none"))
    return "; ".join(parts)


def summary_markdown(
    records: Sequence[Mapping[str, Any]], problems: Sequence[str], stamp: str
) -> str:
    v = verdict(records)
    lines = [
        f"# R5 mutable-column check ({MUTABLE_CHECK_VERSION}, {stamp})",
        "",
        f"Current mutable set (decision 0006): {_set_text()}.",
        "",
        f"OpenCode episodes: {v['episodes']} ({v['pilot_episodes']} pilot, "
        f"{v['episodes'] - v['pilot_episodes']} ad hoc); harness_only "
        f"{v['harness_only_episodes']}, tool_call {v['tool_call_episodes']}.",
        "",
        "**Verdict: "
        + (
            "holds** (every column changed in a harness-only window is in the set)."
            if v["holds"]
            else "does not hold** (see below; the set is not changed by this tool)."
        ),
        "",
    ]
    for o in v["outside_set_harness_only"]:
        short = ", ".join(f"`{e[:8]}`" for e in o["episode_ids"])
        lines.append(
            f"- Outside the set, harness-only: `{o['table']}.{o['column']}` in "
            f"{o['episodes']} episode(s): {short}"
        )
    if v["row_diff_missing"]:
        lines.append("- No row_diff: " + ", ".join(f"`{e[:8]}`" for e in v["row_diff_missing"]))
    lines += [
        "",
        "## Per table and column (episodes in which the column changed)",
        "",
        "| Table | Column | In set | harness_only | tool_call |",
        "|---|---|---|---|---|",
    ]
    for c in column_table(records):
        lines.append(
            f"| `{c['table']}` | `{c['column']}` | {'yes' if c['in_mutable_set'] else 'no'} "
            f"| {c['harness_only_episodes']} | {c['tool_call_episodes']} |"
        )
    lines += [
        "",
        "## Per episode",
        "",
        "| Episode | Run | Cell | Config | Stage | Window | DB tool calls | Deleted rows "
        "| Altered rows | Changed columns | Outside set |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in records:
        changed = "; ".join(f"{t}: {', '.join(c)}" for t, c in r["changed_columns"].items())
        outside = "; ".join(f"{t}: {', '.join(c)}" for t, c in r["outside_mutable_set"].items())
        lines.append(
            f"| `{r['episode_id'][:8]}` | {r['run']} | {r['cell']} | {r['configuration']} "
            f"| {r['rma_stage']} | {r['window']} | {r['db_tool_calls']} | {r['deleted_rows']} "
            f"| {r['altered_rows']} | {changed or '–'} | {outside or '–'} |"
        )
    superseded = [r for r in records if r["superseded_runs"]]
    if superseded:
        lines += ["", "Superseded reports (an earlier run of the same episode):"]
        for r in superseded:
            lines.append(f"- `{r['episode_id'][:8]}`: {', '.join(r['superseded_runs'])}")
    if problems:
        lines += ["", "Problems:"] + [f"- {p}" for p in problems]
    lines += [
        "",
        "Notes: changed columns are the union of `altered_columns` and "
        "`harness_mutable_changes`; columns of deleted rows are not observable. "
        "`tool_call` = any tool call with a change-capable operation on the database "
        "component (untimed in the reports, so `harness_only` is strict); row diffs are per "
        "table, so changes in a `tool_call` episode are not split by writer.",
        "",
    ]
    return "\n".join(lines)


def run(reports_dir: Path, out_root: Path, stamp: str | None = None) -> tuple[Path, str]:
    stamp = stamp or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    records, problems = load_reports(reports_dir)
    out = out_root / stamp
    out.mkdir(parents=True, exist_ok=False)
    with (out / "episodes.jsonl").open("w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, sort_keys=True) + "\n")
    (out / "columns.json").write_text(
        json.dumps(
            {
                "version": MUTABLE_CHECK_VERSION,
                "verdict": verdict(records),
                "columns": column_table(records),
                "problems": list(problems),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    summary = summary_markdown(records, problems, stamp)
    (out / "summary.md").write_text(summary, encoding="utf-8")
    return out, summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.runners.mutable_check")
    parser.add_argument("--reports", type=Path, default=DEFAULT_REPORTS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    out, summary = run(args.reports, args.out)
    sys.stdout.write(summary)
    sys.stdout.write(f"\nwritten: {out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
