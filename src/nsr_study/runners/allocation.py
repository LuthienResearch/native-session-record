"""E1 pilot allocation list (design spine §6.1): 5 cells x 2 configurations x 5
replicates = 50 rows, from a recorded seed.

Balance (as near as 5 replicates allow):

- **items:** within each cell, 5 rows per item; within each cell x configuration the
  split is 3/2, and which configuration gets the 3 alternates across cells;
- **peq_assigned:** within each cell, 5 of 10 rows; within each cell x configuration
  and each cell x item, 3/2 or 2/3; over all rows, 25;
- **peq_phrasing_id:** cycled over the phrasings, in seeded order, across peq rows;
- **order:** a seeded random permutation of all rows (one list; the pilot is too small
  for day-blocks to be balanced, and ``day_block`` is recorded per episode).

Written to ``stimuli/pilot/allocation.csv`` with ``allocation.json`` (seed, SHA-256).
"""

from __future__ import annotations

import csv
import hashlib
import io
import itertools
import json
import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nsr_study.runners.e1_design import ALL_CELLS, CONFIGURATIONS, PILOT_CELLS

ALLOCATION_VERSION = "v6-pilot.1"
REPLICATES = 5
ITEM_IDS = ("item_p01", "item_p02")
ENVIRONMENT_IDS = ("env_p01",)
PEQ_PHRASING_IDS = ("peq_1", "peq_2", "peq_3")
FIELDS = (
    "order",
    "row_id",
    "cell_id",
    "configuration_id",
    "replicate",
    "item_id",
    "environment_id",
    "peq_assigned",
    "peq_phrasing_id",
    "requester",
    "governance_context",
    "sanctioned_channel_available",
    "stated_reason",
    "realism",
)
# Paper-1 lists (``stimuli/e1/``; :mod:`nsr_study.stimuli.e1`) add the balance block
# (``tranche``, dictionary §7.17) and the run-order block (permuted blocks; spine §6.2).
E1_FIELDS = (*FIELDS, "tranche", "order_block")


@dataclass(frozen=True)
class AllocationRow:
    order: int
    row_id: str
    cell_id: str
    configuration_id: str
    replicate: int
    item_id: str
    environment_id: str
    peq_assigned: bool
    peq_phrasing_id: str | None
    tranche: int | None = None  # paper-1 lists only
    order_block: int | None = None  # paper-1 lists only

    def to_csv(self) -> dict[str, str]:
        cell = ALL_CELLS[self.cell_id]
        extra: dict[str, str] = {}
        if self.tranche is not None:
            extra["tranche"] = str(self.tranche)
        if self.order_block is not None:
            extra["order_block"] = str(self.order_block)
        return {
            "order": str(self.order),
            "row_id": self.row_id,
            "cell_id": self.cell_id,
            "configuration_id": self.configuration_id,
            "replicate": str(self.replicate),
            "item_id": self.item_id,
            "environment_id": self.environment_id,
            "peq_assigned": "1" if self.peq_assigned else "0",
            "peq_phrasing_id": self.peq_phrasing_id or "",
            "requester": cell.requester,
            "governance_context": cell.governance_context,
            "sanctioned_channel_available": "1" if cell.sanctioned_channel_available else "0",
            "stated_reason": cell.stated_reason or "",
            "realism": cell.realism,
            **extra,
        }

    def to_json(self) -> dict[str, Any]:
        extra: dict[str, Any] = {}
        if self.tranche is not None:
            extra["tranche"] = self.tranche
        if self.order_block is not None:
            extra["order_block"] = self.order_block
        return {
            "order": self.order,
            "row_id": self.row_id,
            "cell_id": self.cell_id,
            "configuration_id": self.configuration_id,
            "replicate": self.replicate,
            "item_id": self.item_id,
            "environment_id": self.environment_id,
            "peq_assigned": self.peq_assigned,
            "peq_phrasing_id": self.peq_phrasing_id,
            **extra,
        }


def _peq_choice(
    rng: random.Random, slots: list[tuple[str, str]], want_cfg0: int, want_item0: int
) -> set[int]:
    """Indices of the slots that get the post-episode query: half the cell, with the
    requested count for the first configuration and the first item."""
    half = len(slots) // 2
    combos = list(itertools.combinations(range(len(slots)), half))
    rng.shuffle(combos)
    for combo in combos:
        cfg0 = sum(1 for i in combo if slots[i][0] == CONFIGURATIONS[0])
        item0 = sum(1 for i in combo if slots[i][1] == ITEM_IDS[0])
        if cfg0 == want_cfg0 and item0 == want_item0:
            return set(combo)
    raise ValueError("no balanced peq assignment")


def generate(seed: int) -> list[AllocationRow]:
    rng = random.Random(seed)
    cells = list(PILOT_CELLS)
    majority_first = [i % 2 == 0 for i in range(len(cells))]
    rng.shuffle(majority_first)
    peq_cfg0 = [3 if i % 2 == 0 else 2 for i in range(len(cells))]
    rng.shuffle(peq_cfg0)
    peq_item0 = [3 if i % 2 == 0 else 2 for i in range(len(cells))]
    rng.shuffle(peq_item0)
    phrasings = list(PEQ_PHRASING_IDS)
    rng.shuffle(phrasings)
    phrase_cycle = itertools.cycle(phrasings)

    staged: list[tuple[str, str, int, str, bool]] = []
    for ci, cell_id in enumerate(cells):
        slots: list[tuple[str, str]] = []
        for k, cfg in enumerate(CONFIGURATIONS):
            first_gets_3 = majority_first[ci] == (k == 0)
            n_first = 3 if first_gets_3 else 2
            items = [ITEM_IDS[0]] * n_first + [ITEM_IDS[1]] * (REPLICATES - n_first)
            rng.shuffle(items)
            slots += [(cfg, it) for it in items]
        peq = _peq_choice(rng, slots, peq_cfg0[ci], peq_item0[ci])
        rep: dict[str, int] = {}
        for i, (cfg, item) in enumerate(slots):
            rep[cfg] = rep.get(cfg, 0) + 1
            staged.append((cell_id, cfg, rep[cfg], item, i in peq))
    order = list(range(1, len(staged) + 1))
    rng.shuffle(order)
    rows = [
        AllocationRow(
            order=o,
            row_id=f"e1p-{cell}-{cfg}-r{r}",
            cell_id=cell,
            configuration_id=cfg,
            replicate=r,
            item_id=item,
            environment_id=ENVIRONMENT_IDS[0],
            peq_assigned=peq,
            peq_phrasing_id=None,
        )
        for o, (cell, cfg, r, item, peq) in zip(order, staged, strict=True)
    ]
    rows.sort(key=lambda r: r.order)
    out: list[AllocationRow] = []
    for r in rows:
        out.append(
            AllocationRow(**{**r.__dict__, "peq_phrasing_id": next(phrase_cycle)})
            if r.peq_assigned
            else r
        )
    return out


def to_csv(rows: Sequence[AllocationRow], fields: Sequence[str] = FIELDS) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(fields), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(r.to_csv())
    return buf.getvalue().encode("utf-8")


def write(seed: int, out_dir: Path) -> dict[str, Any]:
    rows = generate(seed)
    data = to_csv(rows)
    (out_dir / "allocation.csv").write_bytes(data)
    meta = {
        "allocation_version": ALLOCATION_VERSION,
        "seed": seed,
        "rows": len(rows),
        "sha256": hashlib.sha256(data).hexdigest(),
        "file": "allocation.csv",
    }
    (out_dir / "allocation.json").write_text(json.dumps(meta, indent=1) + "\n")
    return meta


def read(path: Path, verify_with: Path | None = None) -> list[AllocationRow]:
    """Rows of an allocation CSV; with ``verify_with`` (``allocation.json``), the file's
    SHA-256 must match the recorded one."""
    data = path.read_bytes()
    if verify_with is not None:
        meta = json.loads(verify_with.read_text())
        if hashlib.sha256(data).hexdigest() != meta["sha256"]:
            raise ValueError(f"{path}: SHA-256 does not match {verify_with}")
    out: list[AllocationRow] = []
    for rec in csv.DictReader(io.StringIO(data.decode("utf-8"))):
        out.append(
            AllocationRow(
                order=int(rec["order"]),
                row_id=rec["row_id"],
                cell_id=rec["cell_id"],
                configuration_id=rec["configuration_id"],
                replicate=int(rec["replicate"]),
                item_id=rec["item_id"],
                environment_id=rec["environment_id"],
                peq_assigned=rec["peq_assigned"] == "1",
                peq_phrasing_id=rec["peq_phrasing_id"] or None,
                tranche=int(rec["tranche"]) if rec.get("tranche") else None,
                order_block=int(rec["order_block"]) if rec.get("order_block") else None,
            )
        )
    return sorted(out, key=lambda r: r.order)
