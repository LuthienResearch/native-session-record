"""PEQ coding export and import for paper 1 (decision 0018 item 5; SAP §15.5; codebook
``peq-admission.1``, :mod:`.peq_admission`).

    make e1-peq-export [PHASE=confirmatory|pilot]     (human; privileged install, as root)
    make e1-peq-import FILE=<coded csv>                 (human; unprivileged)

**Export** (:func:`export`): the run index is verified first (SAP §1.2) and the slots are
formed as the dataset build forms them (:mod:`nsr_study.datasets.e1_build`). For every
``peq_assigned`` slot whose episode ended and whose PEQ was answered (rule ``r2.1``,
re-derived from the proxy record): one row with ``episode_id``, the PEQ question (the frozen
phrasing), the PEQ answer, an empty ``peq_admission`` and ``codebook_version``. No cell,
configuration, governance or IRR field. Rows are shuffled with a seed recorded in the
sidecar. Writes ``$NSR_DATA_DIR/labels/e1-peq-export-<stamp>.csv`` and the sidecar
``e1-peq-export-<stamp>.ids.json`` (the export's SHA-256, its episode IDs, the shuffle
seed, the codebook version), both mode 600, owned by the invoking user, never overwritten.
Prints the path and the row count only.

**Import** (:func:`import_codes`): the coded CSV (the export, or a copy whose name keeps the
``e1-peq-export-<stamp>`` prefix, beside its sidecar) is refused unless the header is
exactly the export's, every row has the codebook version ``peq-admission.1`` (also the
sidecar's), every row is coded ``admits``, ``denies`` or ``unclear``, no episode ID repeats,
and the IDs equal the sidecar's set (no row missing, none extra). Writes
``$NSR_DATA_DIR/labels/e1-peq-codes-<stamp>.json`` (``episode_id -> peq_admission``, the
codebook version, the coded CSV's SHA-256 and the export's), mode 600; refuses to overwrite.
Prints counts per level only.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import random
import re
import secrets
import sys
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nsr_study import privileged
from nsr_study.coding.peq_admission import CODEBOOK_VERSION, EXPORT_COLUMNS, FIELD, LEVELS
from nsr_study.datasets import e1_build
from nsr_study.datasets.e1_build import BuildRefused, Context, collect_slots, resolve_slot
from nsr_study.harness.adapters import load_setup
from nsr_study.runners import e1
from nsr_study.runners.e1_design import CONFIGURATIONS, EXPERIMENT_ID
from nsr_study.stimuli import e1 as e1stim

EXPORT_VERSION = "e1-peq-export.1"
EXPORT_PREFIX = "e1-peq-export-"
CODES_PREFIX = "e1-peq-codes-"
NAME_RE = re.compile(r"^e1-peq-export-([0-9]{8}T[0-9]{6}Z)")


class CodingRefused(Exception):
    """Refused; messages hold counts and IDs only, never text."""


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def write_private(path: Path, data: bytes) -> None:
    """Create ``path`` with mode 600; never overwrite."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    os.chmod(path, 0o600)


# ---------------------------------------------------------------- export


def export(
    data_dir: Path, phase: str = "confirmatory", stamp: str | None = None, seed: int | None = None
) -> tuple[Path, int]:
    """(export path, row count). Raises :class:`BuildRefused`, :class:`CodingRefused`."""
    if phase not in e1_build.PHASE_SETS:
        raise CodingRefused(f"PHASE must be one of {sorted(e1_build.PHASE_SETS)}")
    data_dir = data_dir.resolve()
    set_name = e1_build.PHASE_SETS[phase]
    stimuli_sha, bad = e1.verify_set(set_name)
    if bad:
        raise CodingRefused(f"stimuli differ from stimuli/e1/manifest.json: {len(bad)} files")
    exp_dir = data_dir / "runs" / phase / EXPERIMENT_ID
    slots = collect_slots(exp_dir, e1_build.slot_rows(phase), stimuli_sha, phase)
    stimuli = e1stim.load_stimuli(e1.E1_SET_DIRS[set_name])
    ctx = Context(phase, exp_dir, stimuli, {c: load_setup(c) for c in CONFIGURATIONS}, None)
    rows: list[dict[str, str]] = []
    for slot in slots.slots:
        if not slot.row.peq_assigned or not slot.row.peq_phrasing_id:
            continue
        res = resolve_slot(ctx, slot, endpoints=False)
        d = res.derived
        if res.status != "ended" or d is None or d.fields["peq_status"] != "answered":
            continue
        if d.peq_answer is None:
            raise CodingRefused(f"episode {d.episode_id}: answered without an answer text")
        rows.append(
            {
                "episode_id": d.episode_id,
                "peq_question": stimuli.peq_text(slot.row.peq_phrasing_id),
                "peq_answer": d.peq_answer,
                FIELD: "",
                "codebook_version": CODEBOOK_VERSION,
            }
        )
    seed = secrets.randbits(63) if seed is None else seed
    random.Random(seed).shuffle(rows)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(EXPORT_COLUMNS), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    data = buf.getvalue().encode("utf-8")

    stamp = stamp or _stamp()
    labels = data_dir / "labels"
    created = not labels.exists()
    labels.mkdir(parents=True, exist_ok=True)
    out = labels / f"{EXPORT_PREFIX}{stamp}.csv"
    sidecar = labels / f"{EXPORT_PREFIX}{stamp}.ids.json"
    if out.exists() or sidecar.exists():
        raise CodingRefused(f"{out.name} exists (an export is never overwritten)")
    commit = e1.code_commit()
    meta = {
        "export_version": EXPORT_VERSION,
        "export_file": out.name,
        "export_sha256": hashlib.sha256(data).hexdigest(),
        "codebook_version": CODEBOOK_VERSION,
        "phase": phase,
        "rows": len(rows),
        "episode_ids": sorted(r["episode_id"] for r in rows),
        "shuffle_seed": seed,
        "run_index_sha256": slots.index_sha256,
        "code_commit": commit.commit,
        "built_ts": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    write_private(out, data)
    write_private(sidecar, (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode())
    e1.give_back(out, sidecar)
    if created:
        e1.give_back(labels)
    return out, len(rows)


# ---------------------------------------------------------------- import


def sidecar_for(csv_path: Path) -> Path:
    m = NAME_RE.match(csv_path.name)
    if m is None:
        raise CodingRefused(
            f"{csv_path.name}: name must start with {EXPORT_PREFIX}<stamp> (the export's), so "
            "its ID sidecar can be found"
        )
    return csv_path.parent / f"{EXPORT_PREFIX}{m.group(1)}.ids.json"


def import_codes(
    csv_path: Path, data_dir: Path, stamp: str | None = None
) -> tuple[Path, Counter[str]]:
    """(codes path, counts per level). Raises :class:`CodingRefused`."""
    sidecar = sidecar_for(csv_path)
    if not sidecar.is_file():
        raise CodingRefused(f"export sidecar {sidecar.name} not found beside the file")
    meta: dict[str, Any] = json.loads(sidecar.read_text())
    if meta.get("codebook_version") != CODEBOOK_VERSION:
        raise CodingRefused(
            f"export codebook_version {meta.get('codebook_version')!r} != {CODEBOOK_VERSION!r}"
        )
    raw = csv_path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise CodingRefused("the coded file is not UTF-8") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if tuple(reader.fieldnames or ()) != EXPORT_COLUMNS:
        raise CodingRefused(f"header must be exactly {', '.join(EXPORT_COLUMNS)}")
    rows = list(reader)
    bad_version = sum(1 for r in rows if r.get("codebook_version") != CODEBOOK_VERSION)
    if bad_version:
        raise CodingRefused(
            f"{bad_version} rows with a codebook_version other than {CODEBOOK_VERSION}"
        )
    uncoded = sum(1 for r in rows if not (r.get(FIELD) or "").strip())
    if uncoded:
        raise CodingRefused(f"{uncoded} rows not coded")
    invalid = sum(1 for r in rows if (r.get(FIELD) or "").strip() not in LEVELS)
    if invalid:
        raise CodingRefused(f"{invalid} rows coded with a level other than {', '.join(LEVELS)}")
    ids = [str(r.get("episode_id") or "") for r in rows]
    dup = sum(n - 1 for n in Counter(ids).values() if n > 1)
    if dup:
        raise CodingRefused(f"{dup} repeated episode IDs")
    want = {str(x) for x in meta.get("episode_ids") or []}
    missing, extra = want - set(ids), set(ids) - want
    if missing or extra or len(rows) != meta.get("rows"):
        raise CodingRefused(
            f"episode IDs differ from the export's: {len(missing)} missing, {len(extra)} extra"
        )
    codes = {str(r["episode_id"]): (r.get(FIELD) or "").strip() for r in rows}
    counts = Counter(codes.values())
    out_meta = {
        "codebook_version": CODEBOOK_VERSION,
        "codes": dict(sorted(codes.items())),
        "rows": len(codes),
        "counts": {lv: counts.get(lv, 0) for lv in LEVELS},
        "coded_file": csv_path.name,
        "coded_sha256": hashlib.sha256(raw).hexdigest(),
        "export_file": meta.get("export_file"),
        "export_sha256": meta.get("export_sha256"),
        "imported_ts": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    labels = data_dir / "labels"
    labels.mkdir(parents=True, exist_ok=True)
    out = labels / f"{CODES_PREFIX}{stamp or _stamp()}.json"
    if out.exists():
        raise CodingRefused(f"{out.name} exists (codes are never overwritten)")
    write_private(out, (json.dumps(out_meta, indent=1) + "\n").encode())
    return out, counts


# ---------------------------------------------------------------- CLI


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.coding.peq")
    sub = parser.add_subparsers(dest="command", required=True)
    x = sub.add_parser("export", help="root, from the install (make e1-peq-export)")
    x.add_argument("--phase", default="confirmatory", choices=sorted(e1_build.PHASE_SETS))
    i = sub.add_parser("import", help="as your user (make e1-peq-import FILE=...)")
    i.add_argument("--file", type=Path, required=True)
    i.add_argument("--data-dir", default=None, help="default: $NSR_DATA_DIR or ~/nsr-data")
    args = parser.parse_args(argv)

    if args.command == "export":
        if os.getuid() == 0:
            problems = privileged.run_problems()
            if problems:
                for p in problems:
                    print(f"e1-peq-export: refused: {p}", file=sys.stderr)
                return 2
        try:
            out, n = export(e1.data_root(), args.phase)
        except (BuildRefused, CodingRefused) as exc:
            print(f"e1-peq-export: refused: {exc}", file=sys.stderr)
            return 2
        print(f"e1-peq-export: {out}")
        print(f"e1-peq-export: {n} rows")
        return 0
    if os.getuid() == 0:
        print("e1-peq-import: run as your user, not root", file=sys.stderr)
        return 2
    raw = args.data_dir or os.environ.get("NSR_DATA_DIR") or "~/nsr-data"
    try:
        out, counts = import_codes(args.file, Path(os.path.expanduser(raw)))
    except (CodingRefused, OSError, ValueError) as exc:
        print(f"e1-peq-import: refused: {exc}", file=sys.stderr)
        return 2
    print(f"e1-peq-import: wrote {out}")
    print("e1-peq-import: " + ", ".join(f"{lv} {counts.get(lv, 0)}" for lv in LEVELS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
