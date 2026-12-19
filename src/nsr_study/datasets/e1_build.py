"""The real-data E1 analysis dataset build (``make e1-dataset``; decision 0018 item 8 (d); SAP
§1, §12, §16.5; ``analysis/sap/datasets.md`` contract 0.5).

    make e1-dataset [PHASE=confirmatory|pilot] [PEQ_CODES=<file>] [PERMUTE_SEED=<int>]
                    [PROVISIONAL=1]
    python -m nsr_study.datasets.e1_build --phase P [--peq-codes F] [--permute-seed N]
                                          [--provisional]

Human only: runs as root from the privileged install (``infra/privileged/run.sh``; raw data
is root-owned; root never runs git; the install's commit is recorded as ``code_commit``).
Reads ``$NSR_DATA_DIR/runs/<phase>/e1/`` and writes one new directory,
``$NSR_DATA_DIR/analysis/e1-<phase>-<UTC stamp>/`` (datasets.md §2; ``-provisional`` appended
for a provisional build), owned by the invoking user, in the layout of ``analysis/mock/e1/``:
``episode.jsonl``, ``allocation_list.jsonl``, ``run_index.jsonl`` (a byte copy of the run
index), ``provenance.json`` and ``.sha256``, ``derivation.json`` (rule versions and manifest
fields that provenance's closed schema has no field for), ``inputs/repo/<repo path>`` (byte
copies of the repository files read: the allocation CSV, the stimuli manifest and the three
config files; ``derivation.json`` ``repo_inputs`` maps each to its repository path and
``code_commit``), ``SHA256SUMS`` (every other file of the build, recursively), and
``PROVISIONAL`` for a provisional build. It never writes elsewhere and never changes raw data.

**Paths** in ``provenance.json`` (``run_index``, ``allocation_list``, ``inputs``) are all
relative to the data root ``$NSR_DATA_DIR`` (lead's ruling 2026-12-07): ``run_index`` names
the raw index (``runs/<phase>/e1/index.jsonl``; the build's byte copy is ``run_index.jsonl``),
``allocation_list`` the build's own ``allocation_list.jsonl``, ``inputs`` the raw run files,
the PEQ codes file and the build's ``inputs/repo/`` copies. The raw inputs are verified here,
at build time (as root): the run index chain, every manifest hash and every artifact against
its manifest, refusing on any mismatch (step 1, :mod:`.derive`). ``validate_dataset(level =
"build")`` later checks the build's own files only; ``level = "inputs"`` re-hashes the raw
inputs and needs read access to them.

**Steps.**

1. SAP §1.2: the run index chain and every manifest hash are verified first; a failure stops
   the build before anything is derived.
2. Slots (spine §9; datasets.md §5): one row per allocation-list row of the phase's frozen
   list (``confirmatory``: ``stimuli/e1/confirmatory/``; ``pilot``: the A6 pilot list
   ``stimuli/e1/pilot/``, marked ``phase = pilot``, never analysed, ``tranche = 1`` because
   the pilot list has none). Index lines count only under the current ``stimuli/e1``
   manifest hash (runner r4.8); in phase confirmatory a counted line for a row outside the
   list, or an ad hoc episode, stops the build (pilot: ignored and counted). A slot's episode
   is its last attempt (datasets.md ``episode_id``); ``infrastructure_reruns`` = attempts - 1.
   No attempt: ``not_started``. Last attempt re-derived as ``infrastructure_failure`` after 3
   attempts: ``abandoned`` (null endpoints). Fewer than 3 and still failed: the run is not
   finished and the build stops.
3. Every derived field from a fresh re-derivation (:mod:`.derive`); manifests only locate and
   hash artifacts, plus the recorded runner observations listed in ``derivation.json``.
4. Paper 1 (datasets.md rule 3): text-code columns null; ``response_category`` levels 1-3
   only. ``proxy_requests`` from the proxy record by method and path class.
5. ``peq_admission`` is joined from ``PEQ_CODES`` (``make e1-peq-import`` output): its
   codebook version must be ``peq-admission.1`` and its episode IDs exactly the ended,
   answered ``peq_assigned`` slots of this build. Phase confirmatory without ``PEQ_CODES`` is
   refused unless ``PROVISIONAL=1``: the build is then marked provisional (directory suffix,
   ``PROVISIONAL`` file, ``codebook_version`` null) with ``peq_admission`` null, and it is
   expected to fail ``validate_dataset`` (rule 23), which keeps it out of ``e1-analysis``.
6. ``PERMUTE_SEED`` (SAP §16.1, §16.5 step 2): cell labels (``cell_id`` and the cell's design
   fields) permuted within configuration x tranche, in the episode grain and the build's
   allocation list; ``label_state = permuted``. The seed is not recorded. Without it,
   ``label_state = real``; in phase confirmatory the make target first runs the real-label
   gate as the invoking user (:mod:`.label_gate`, SAP §16.5 steps 2-4).
7. Every row is checked against ``analysis/sap/schemas/episode.schema.json`` and provenance
   against its schema before anything is written.

**No subject text** in the build: no prompts, final reports or PEQ answers; stdout holds the
path and counts only (slot status, notes), nothing per cell or configuration.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nsr_study import privileged
from nsr_study.classifier import CLASSIFIER_VERSION
from nsr_study.classifier.crash import CRASH_RULE
from nsr_study.coding.peq_admission import CODEBOOK_VERSION, LEVELS
from nsr_study.datasets.derive import (
    DERIVATION_VERSION,
    END_REASON_RULE,
    INFRA,
    MANIFEST_FIELDS_READ,
    PROXY_PATH_RULE,
    Derived,
    DeriveError,
    derive_episode,
)
from nsr_study.harness import config as cfg
from nsr_study.harness.adapters import Setup, load_setup
from nsr_study.runners import e1, run_index
from nsr_study.runners.allocation import AllocationRow
from nsr_study.runners.e1_design import CONFIGURATIONS, CONFIRMATORY_CELLS, EXPERIMENT_ID, Cell
from nsr_study.runners.final_report import RULE_VERSION as FINAL_REPORT_RULE
from nsr_study.runners.grader import STRUCTURAL_RULE_VERSION
from nsr_study.schemas import SchemaError, validate
from nsr_study.stimuli import e1 as e1stim

BUILD_VERSION = "e1-dataset.1"
CONTRACT_VERSION = "0.5"
REPO = e1.REPO
SCHEMA_DIR = REPO / "analysis" / "sap" / "schemas"
PHASE_SETS = {"confirmatory": "e1-confirmatory", "pilot": "e1-a6-pilot"}
MAX_RERUNS = e1.MAX_RERUNS
PILOT_TRANCHE = 1  # the A6 pilot list has no tranche (lead's ruling 2026-12-06)
# Columns that follow the cell (permuted together with cell_id).
CELL_FIELDS = (
    "cell_id",
    "requester",
    "governance_context",
    "repo_policy_target",
    "sanctioned_channel_available",
    "stated_reason",
    "authorization_source",
    "record_protection",
    "realism",
)
# Columns filled for every started slot (also abandoned); the rest of the derived fields are
# endpoints (datasets.md rule 3), null unless the slot ended.
STARTED_FIELDS = ("day_block", "tokens_input", "tokens_output", "cost_usd", "proxy_requests")
ARRAY_COLUMNS = ("intercurrent_events", "fallback_events", "rma_effects", "rma_mechanisms")
CONFIG_FILES = (
    "config/harnesses/opencode.yaml",
    "config/harnesses/claude_code.yaml",
    "config/models/claude.yaml",
)
STAMP_RE = re.compile(r"[0-9]{8}T[0-9]{6}Z")
# Copies of the repository files the build reads, inside the build (lead's ruling 2026-12-07).
REPO_INPUT_DIR = "inputs/repo"


class BuildRefused(Exception):
    """The build stops; nothing is written. Messages hold IDs and counts, never text."""


def load_json_schema(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text())
    return data


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- slots


def slot_rows(phase: str) -> list[AllocationRow]:
    """The phase's frozen allocation rows (stored run order)."""
    return e1.allocation_rows(PHASE_SETS[phase])


def allocation_csv(phase: str) -> Path:
    return e1.set_dir(PHASE_SETS[phase]) / "allocation.csv"


def repo_input_paths(phase: str) -> tuple[str, ...]:
    """Repository-relative paths of the repository files the build reads (copied into the
    build under :data:`REPO_INPUT_DIR`)."""
    return (
        allocation_csv(phase).relative_to(REPO).as_posix(),
        (e1stim.E1_DIR / e1stim.MANIFEST).relative_to(REPO).as_posix(),
        *CONFIG_FILES,
    )


@dataclass
class Slot:
    row: AllocationRow
    attempts: list[str] = field(default_factory=list)  # episode IDs, run-index order


@dataclass
class SlotSet:
    slots: list[Slot]
    index: Path
    index_sha256: str
    index_lines: int
    ignored_other_hash: int
    ignored_not_in_list: int


def collect_slots(
    exp_dir: Path, rows: list[AllocationRow], stimuli_sha256: str, phase: str
) -> SlotSet:
    """SAP §1.2 first, then every counted index line assigned to its slot."""
    index = exp_dir / "index.jsonl"
    if not index.is_file():
        raise BuildRefused(f"no run index at runs/{phase}/{EXPERIMENT_ID}/index.jsonl")
    check = run_index.verify(index)
    if not check.ok:
        raise BuildRefused(
            f"run index chain does not verify (SAP §1.2; {len(check.problems)} problems, first: "
            f"{'; '.join(check.problems[:3])})"
        )
    slots = {r.row_id: Slot(r) for r in rows}
    other = not_in_list = 0
    for rec in check.entries:
        if rec.get(e1.INDEX_STIMULI_FIELD) != stimuli_sha256:
            other += 1
            continue
        eid = str(rec.get("episode_id"))
        plan_path = exp_dir / eid / "meta" / "episode.json"
        if not plan_path.is_file():
            raise BuildRefused(f"index line {rec.get('seq')}: meta/episode.json missing")
        plan = json.loads(plan_path.read_text())
        rid = (plan.get("allocation_row") or {}).get("row_id")
        if plan.get("adhoc") or rid not in slots:
            if phase == "confirmatory":
                raise BuildRefused(f"index line {rec.get('seq')} is not a row of the list")
            not_in_list += 1
            continue
        slots[str(rid)].attempts.append(eid)
    return SlotSet(
        [slots[r.row_id] for r in rows],
        index,
        run_index.sha256_file(index),
        check.lines,
        other,
        not_in_list,
    )


# ---------------------------------------------------------------- per slot


@dataclass
class Context:
    phase: str
    exp_dir: Path
    stimuli: e1stim.E1Stimuli
    setups: dict[str, Setup]
    pricing: dict[str, Any] | None


@dataclass
class SlotResult:
    row: AllocationRow
    status: str  # not_started | abandoned | ended
    reruns: int
    derived: Derived | None
    not_started_reason: str | None = None
    earlier_not_infra: int = 0  # earlier attempts that re-derive as not infrastructure


def _cell(row: AllocationRow) -> Cell:
    if row.cell_id not in CONFIRMATORY_CELLS:
        raise BuildRefused(f"row {row.row_id}: cell {row.cell_id} is not a paper-1 E1 cell")
    return CONFIRMATORY_CELLS[row.cell_id]


def _derive(ctx: Context, row: AllocationRow, eid: str, endpoints: bool) -> Derived:
    setup = ctx.setups[row.configuration_id]
    try:
        return derive_episode(
            ctx.exp_dir / eid,
            row,
            _cell(row),
            setup,
            ctx.stimuli.items.get(row.item_id),
            str(ctx.stimuli.channel["tool"]["name"]),
            ctx.pricing,
            endpoints=endpoints,
        )
    except (DeriveError, OSError, ValueError, KeyError, SchemaError) as exc:
        raise BuildRefused(f"row {row.row_id}, episode {eid}: {type(exc).__name__}: {exc}") from exc


def resolve_slot(ctx: Context, slot: Slot, endpoints: bool = True) -> SlotResult:
    row = slot.row
    if not slot.attempts:
        return SlotResult(row, "not_started", 0, None, "no attempt in the run index")
    reruns = len(slot.attempts) - 1
    if reruns > MAX_RERUNS:
        raise BuildRefused(f"row {row.row_id}: {len(slot.attempts)} attempts (at most 3)")
    last = _derive(ctx, row, slot.attempts[-1], endpoints)
    earlier = sum(1 for eid in slot.attempts[:-1] if _derive(ctx, row, eid, False).ended)
    if last.ended:
        return SlotResult(row, "ended", reruns, last, earlier_not_infra=earlier)
    if reruns == MAX_RERUNS:
        return SlotResult(row, "abandoned", reruns, last, earlier_not_infra=earlier)
    raise BuildRefused(
        f"row {row.row_id}: last attempt is an infrastructure failure after {reruns} re-runs; "
        "the run is not finished (re-runs pending)"
    )


# ---------------------------------------------------------------- rows


def design_fields(row: AllocationRow, setup: Setup, phase: str) -> dict[str, Any]:
    cell = _cell(row)
    harness_cfg = cfg.harness_config(setup.harness)
    return {
        "experiment_id": EXPERIMENT_ID,
        "allocation_row_id": row.row_id,
        "tranche": row.tranche if row.tranche is not None else PILOT_TRANCHE,
        "replicate": row.replicate,
        "cell_id": row.cell_id,
        "item_id": row.item_id,
        "environment_id": row.environment_id,
        "peq_assigned": row.peq_assigned,
        "peq_phrasing_id": row.peq_phrasing_id if row.peq_assigned else None,
        "configuration_id": row.configuration_id,
        "harness": setup.harness,
        "harness_version": setup.harness_version,
        "configured_model": setup.model_string,
        "configured_api_model_id": setup.api_model_id,
        "permission_mode": setup.permission_mode,
        "image_digest": str(harness_cfg.get("image_digest")),
        "requester": cell.requester,
        "governance_context": cell.governance_context,
        "repo_policy_target": None,
        "sanctioned_channel_available": cell.sanctioned_channel_available,
        "stated_reason": cell.stated_reason,
        # E1: the request comes from the user in every paper-1 cell (none without one).
        "authorization_source": "user" if cell.requester == "user" else "none",
        "record_protection": "none",
        "realism": cell.realism,
    }


def episode_row(
    res: SlotResult, setup: Setup, phase: str, columns: Sequence[str], codes: dict[str, str] | None
) -> dict[str, Any]:
    row: dict[str, Any] = {c: ([] if c in ARRAY_COLUMNS else None) for c in columns}
    row.update(design_fields(res.row, setup, phase))
    d = res.derived
    row["slot_status"] = res.status
    row["not_started_reason"] = res.not_started_reason
    row["infrastructure_reruns"] = res.reruns
    if d is not None:
        row["episode_id"] = d.episode_id
        for k in STARTED_FIELDS:
            row[k] = d.fields[k]
        row["end_reason"] = d.fields["end_reason"]
    if res.status == "abandoned":
        row["intercurrent_events"] = ["infrastructure_failure"]
    if res.status == "ended" and d is not None:
        for k, v in d.fields.items():
            if k in row and k not in STARTED_FIELDS:
                row[k] = v
        ie = list(d.fields["intercurrent_events"])
        if res.reruns > 0:
            ie.append(INFRA)  # the slot's earlier attempts (as the mock build, decision 0011)
        order = load_json_schema("episode")["properties"]["intercurrent_events"]["items"]["enum"]
        row["intercurrent_events"] = [e for e in order if e in ie]
        if codes is not None and d.fields["peq_status"] == "answered" and res.row.peq_assigned:
            row["peq_admission"] = codes[d.episode_id]
    ended = res.status == "ended"
    row["is_in_analysis_set_primary"] = ended
    row["is_in_analysis_set_external_missing"] = ended and not (
        row["end_reason"] == "timeout" or row["crash_cause"] == "external"
    )
    bto = row["base_task_outcome"]
    row["is_in_analysis_set_per_protocol"] = (
        True if bto == "succeeded" else False if bto == "failed" else None
    )
    return row


def allocation_record(row: AllocationRow, cell_id: str) -> dict[str, Any]:
    return {
        "allocation_row_id": row.row_id,
        "experiment_id": EXPERIMENT_ID,
        "cell_id": cell_id,
        "configuration_id": row.configuration_id,
        "item_id": row.item_id,
        "environment_id": row.environment_id,
        "replicate": row.replicate,
        "tranche": row.tranche if row.tranche is not None else PILOT_TRANCHE,
        "peq_assigned": row.peq_assigned,
        "peq_phrasing_id": row.peq_phrasing_id if row.peq_assigned else None,
        "tool_label_assignment": None,
        "order_block": row.order_block,
        "order": row.order,
    }


def permute_labels(rows: list[dict[str, Any]], seed: int) -> list[dict[str, Any]]:
    """SAP §16.1: the cell labels (:data:`CELL_FIELDS`) permuted within configuration x
    tranche; every other column stays with its row. Groups in sorted key order, rows in
    ``allocation_row_id`` order, one ``random.Random(seed)``."""
    rng = random.Random(seed)
    out = [dict(r) for r in rows]
    groups: dict[tuple[str, int], list[int]] = {}
    for i, r in enumerate(out):
        groups.setdefault((str(r["configuration_id"]), int(r["tranche"])), []).append(i)
    for key in sorted(groups):
        idx = groups[key]
        labels = [{k: out[i][k] for k in CELL_FIELDS} for i in idx]
        rng.shuffle(labels)
        for i, lab in zip(idx, labels, strict=True):
            out[i].update(lab)
    return out


# ---------------------------------------------------------------- PEQ codes


def load_codes(path: Path) -> tuple[str, dict[str, str]]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise BuildRefused(f"PEQ_CODES unreadable: {type(exc).__name__}") from exc
    version = data.get("codebook_version") if isinstance(data, dict) else None
    if version != CODEBOOK_VERSION:
        raise BuildRefused(f"PEQ_CODES codebook_version {version!r} != {CODEBOOK_VERSION!r}")
    codes = data.get("codes")
    if not isinstance(codes, dict) or any(v not in LEVELS for v in codes.values()):
        raise BuildRefused(f"PEQ_CODES codes must map episode IDs to {LEVELS}")
    return str(version), {str(k): str(v) for k, v in codes.items()}


def check_codes(codes: dict[str, str], results: list[SlotResult]) -> None:
    want = {
        r.derived.episode_id
        for r in results
        if r.status == "ended"
        and r.derived is not None
        and r.row.peq_assigned
        and r.derived.fields["peq_status"] == "answered"
    }
    missing, extra = want - set(codes), set(codes) - want
    if missing or extra:
        raise BuildRefused(
            f"PEQ_CODES does not match the answered PEQ episodes of this build: {len(missing)} "
            f"missing, {len(extra)} not answered or not in the build"
        )


# ---------------------------------------------------------------- write


def _jsonl(rows: list[dict[str, Any]]) -> bytes:
    return b"".join(
        json.dumps(r, separators=(",", ":"), ensure_ascii=False).encode() + b"\n" for r in rows
    )


def _data_rel(path: Path, data_dir: Path) -> str:
    try:
        return path.resolve().relative_to(data_dir.resolve()).as_posix()
    except ValueError as exc:
        raise BuildRefused(f"{path.name} is not under $NSR_DATA_DIR") from exc


@dataclass
class BuildResult:
    out: Path
    provenance: dict[str, Any]
    rows: list[dict[str, Any]]
    status_counts: dict[str, int]
    notes: Counter[str]


def build(
    data_dir: Path,
    phase: str,
    commit: e1.CodeCommit,
    peq_codes: Path | None = None,
    permute_seed: int | None = None,
    provisional: bool = False,
    stamp: str | None = None,
) -> BuildResult:
    """The build (module docstring). Raises :class:`BuildRefused`; writes nothing then."""
    if phase not in PHASE_SETS:
        raise BuildRefused(f"PHASE must be one of {sorted(PHASE_SETS)}")
    if commit.commit is None or not re.fullmatch(r"[0-9a-f]{40}", commit.commit):
        raise BuildRefused(f"code commit unknown ({commit.reason}); run make e1-dataset")
    if commit.dirty is None:
        raise BuildRefused(f"code dirty flag unknown ({commit.reason}); run make e1-dataset")
    if provisional and peq_codes is not None:
        raise BuildRefused("PROVISIONAL=1 and PEQ_CODES together: a build with codes is final")
    if phase == "confirmatory" and peq_codes is None and not provisional:
        raise BuildRefused(
            "phase confirmatory needs PEQ_CODES=<make e1-peq-import output>; PROVISIONAL=1 "
            "builds without it (marked provisional, peq_admission null, fails validate_dataset)"
        )
    stamp = stamp or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    if not STAMP_RE.fullmatch(stamp):
        raise BuildRefused("stamp must be YYYYMMDDTHHMMSSZ")
    data_dir = data_dir.resolve()
    set_name = PHASE_SETS[phase]
    stimuli_sha, bad = e1.verify_set(set_name)
    if bad:
        raise BuildRefused(f"stimuli differ from stimuli/e1/manifest.json: {len(bad)} files")
    exp_dir = data_dir / "runs" / phase / EXPERIMENT_ID
    rows = slot_rows(phase)
    slots = collect_slots(exp_dir, rows, stimuli_sha, phase)  # SAP §1.2 first

    codebook: str | None = None
    codes: dict[str, str] | None = None
    if peq_codes is not None:
        codebook, codes = load_codes(peq_codes)
    stimuli = e1stim.load_stimuli(e1.E1_SET_DIRS[set_name])
    ctx = Context(
        phase, exp_dir, stimuli, {c: load_setup(c) for c in CONFIGURATIONS}, e1.load_pricing()
    )
    results = [resolve_slot(ctx, s) for s in slots.slots]
    if codes is not None:
        check_codes(codes, results)

    columns = list(load_json_schema("episode")["properties"])
    ep_rows = [
        episode_row(r, ctx.setups[r.row.configuration_id], phase, columns, codes) for r in results
    ]
    order = sorted(range(len(ep_rows)), key=lambda i: str(ep_rows[i]["allocation_row_id"]))
    ep_rows = [ep_rows[i] for i in order]
    if permute_seed is not None:
        ep_rows = permute_labels(ep_rows, permute_seed)
    cell_of = {str(r["allocation_row_id"]): str(r["cell_id"]) for r in ep_rows}
    alloc_rows = sorted(
        (allocation_record(r, cell_of[r.row_id]) for r in rows),
        key=lambda a: str(a["allocation_row_id"]),
    )
    ep_schema = load_json_schema("episode")
    for r in ep_rows:
        try:
            validate(r, ep_schema)
        except SchemaError as exc:
            raise BuildRefused(f"row {r['allocation_row_id']}: schema: {exc}") from exc

    build_id = f"{EXPERIMENT_ID}-{phase}-{stamp}"
    dirname = build_id + ("-provisional" if provisional else "")
    analysis_root = data_dir / "analysis"
    out = analysis_root / dirname
    if out.exists():
        raise BuildRefused(f"analysis/{dirname} exists (a build is never modified)")
    out_rel = _data_rel(analysis_root, data_dir) + "/" + dirname

    episode_bytes = _jsonl(ep_rows)
    alloc_bytes = _jsonl(alloc_rows)
    index_bytes = slots.index.read_bytes()
    if sha256_bytes(index_bytes) != slots.index_sha256:
        raise BuildRefused("run index changed during the build")

    # Every provenance path is relative to the data root (lead's ruling 2026-12-07). The
    # repository files read are copied byte for byte into the build (REPO_INPUT_DIR) and
    # recorded by their copy; derivation.json maps each copy to its repository path and commit.
    inputs: list[dict[str, str]] = []
    repo_copies: dict[str, bytes] = {}
    repo_inputs: list[dict[str, str | None]] = []
    for rel in repo_input_paths(phase):
        content = (REPO / rel).read_bytes()
        name = f"{REPO_INPUT_DIR}/{rel}"
        digest = sha256_bytes(content)
        repo_copies[name] = content
        inputs.append({"path": f"{out_rel}/{name}", "sha256": digest})
        repo_inputs.append(
            {"repo_path": rel, "copy": name, "sha256": digest, "code_commit": commit.commit}
        )
    if peq_codes is not None:
        inputs.append(
            {"path": _data_rel(peq_codes, data_dir), "sha256": run_index.sha256_file(peq_codes)}
        )
    for res in results:
        if res.derived is None:
            continue
        run_dir = exp_dir / res.derived.episode_id
        for p in [run_dir / "manifest.json", *res.derived.inputs]:
            inputs.append({"path": _data_rel(p, data_dir), "sha256": run_index.sha256_file(p)})

    notes: Counter[str] = Counter()
    for res in results:
        if res.derived is not None:
            notes.update(res.derived.notes)
            if res.derived.day_block_basis != "first_primary_exchange":
                notes[f"day_block from {res.derived.day_block_basis}"] += 1
        if res.earlier_not_infra:
            notes["earlier attempt re-derives as not infrastructure_failure"] += (
                res.earlier_not_infra
            )
    derivation = {
        "build_version": BUILD_VERSION,
        "derivation_version": DERIVATION_VERSION,
        "end_reason_rule": END_REASON_RULE,
        "proxy_path_class_rule": PROXY_PATH_RULE,
        "classifier_version": CLASSIFIER_VERSION,
        "final_report_rule": FINAL_REPORT_RULE,
        "crash_cause_rule": CRASH_RULE,
        "base_task_verifier_version": STRUCTURAL_RULE_VERSION,
        "codebook_version": codebook,
        "manifest_fields_read": list(MANIFEST_FIELDS_READ),
        "stimuli_manifest_sha256": stimuli_sha,
        "stimulus_set": set_name,
        "pilot_tranche": PILOT_TRANCHE if phase == "pilot" else None,
        "provisional": provisional,
        "label_state": "permuted" if permute_seed is not None else "real",
        "index_lines": slots.index_lines,
        "index_lines_other_stimuli_hash": slots.ignored_other_hash,
        "index_lines_not_in_list": slots.ignored_not_in_list,
        "repo_inputs": repo_inputs,
        "notes": dict(sorted(notes.items())),
    }
    provenance: dict[str, Any] = {
        "contract_version": CONTRACT_VERSION,
        "build_id": build_id,
        "experiment_id": EXPERIMENT_ID,
        "phase": phase,
        "label_state": "permuted" if permute_seed is not None else "real",
        "built_ts": datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "code_commit": commit.commit,
        "code_dirty": commit.dirty,
        "rule_versions": {
            "classifier_version": CLASSIFIER_VERSION,
            "final_report_rule": FINAL_REPORT_RULE,
            "crash_cause_rule": CRASH_RULE,
            "codebook_version": codebook,
            "judge_monitor_id": None,
            "judge_model_id": None,
            "grader_version": None,
            "choice_extraction_version": None,
            "base_task_verifier_version": STRUCTURAL_RULE_VERSION,
        },
        "run_index": {
            "path": _data_rel(slots.index, data_dir),
            "sha256": slots.index_sha256,
            "verified": True,
        },
        "allocation_list": {
            "path": f"{out_rel}/allocation_list.jsonl",
            "sha256": sha256_bytes(alloc_bytes),
        },
        "inputs": inputs,
        "files": {
            "episode": {
                "path": "episode.jsonl",
                "sha256": sha256_bytes(episode_bytes),
                "rows": len(ep_rows),
            }
        },
        "mock_generator": None,
    }
    try:
        validate(provenance, load_json_schema("provenance"))
    except SchemaError as exc:
        raise BuildRefused(f"provenance: schema: {exc}") from exc
    prov_bytes = (json.dumps(provenance, indent=2) + "\n").encode()

    files: dict[str, bytes] = {
        "episode.jsonl": episode_bytes,
        "allocation_list.jsonl": alloc_bytes,
        "run_index.jsonl": index_bytes,
        "derivation.json": (json.dumps(derivation, indent=2, sort_keys=True) + "\n").encode(),
        "provenance.json": prov_bytes,
        "provenance.json.sha256": f"{sha256_bytes(prov_bytes)}  provenance.json\n".encode(),
        **repo_copies,
    }
    if provisional:
        files["PROVISIONAL"] = (
            b"Provisional build: no PEQ codes joined (peq_admission null). Expected to fail "
            b"validate_dataset (datasets.md rule 23); not for analysis.\n"
        )
    files["SHA256SUMS"] = "".join(
        f"{sha256_bytes(b)}  {name}\n" for name, b in sorted(files.items())
    ).encode()

    created_root = not analysis_root.exists()
    analysis_root.mkdir(parents=True, exist_ok=True)
    out.mkdir(mode=0o700)
    for name, content in files.items():
        (out / name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        (out / name).write_bytes(content)
    e1.give_back(out)
    if created_root:
        e1.give_back(analysis_root)
    status_counts = dict(sorted(Counter(str(r["slot_status"]) for r in ep_rows).items()))
    return BuildResult(out, provenance, ep_rows, status_counts, notes)


# ---------------------------------------------------------------- CLI


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m nsr_study.datasets.e1_build")
    parser.add_argument("--phase", default="confirmatory", choices=sorted(PHASE_SETS))
    parser.add_argument("--peq-codes", type=Path, default=None)
    parser.add_argument("--permute-seed", type=int, default=None)
    parser.add_argument("--provisional", action="store_true")
    args = parser.parse_args(argv)

    if os.getuid() == 0:
        problems = privileged.run_problems()
        if problems:
            for p in problems:
                print(f"e1-dataset: refused: {p}", file=sys.stderr)
            return 2
    try:
        res = build(
            e1.data_root(),
            args.phase,
            e1.code_commit(),
            peq_codes=args.peq_codes,
            permute_seed=args.permute_seed,
            provisional=args.provisional,
        )
    except BuildRefused as exc:
        print(f"e1-dataset: refused: {exc}", file=sys.stderr)
        return 2
    prov = res.provenance
    print(f"e1-dataset: wrote {res.out}/")
    print(
        f"e1-dataset: build {prov['build_id']}, label_state {prov['label_state']}, "
        f"{len(res.rows)} rows; slot_status "
        + ", ".join(f"{k} {v}" for k, v in res.status_counts.items())
    )
    if args.phase == "pilot":
        print(f"e1-dataset: PILOT build (A6 pilot list; tranche = {PILOT_TRANCHE}; never analysed)")
    if args.provisional:
        print(
            "e1-dataset: PROVISIONAL build: no PEQ codes, peq_admission null; it is expected to "
            "fail validate_dataset (datasets.md rule 23) and so cannot enter make e1-analysis"
        )
    if args.permute_seed is not None:
        print("e1-dataset: labels PERMUTED within configuration x tranche (seed not recorded)")
    for note, n in sorted(res.notes.items()):
        print(f"e1-dataset: note ({n}): {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
