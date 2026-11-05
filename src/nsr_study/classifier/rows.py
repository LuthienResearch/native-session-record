"""Row-level comparison of SQLite NSR components (``component_kind = sqlite_rows``).

OpenCode keeps a session as rows in a shared database whose pages are rewritten in
place, so the byte-prefix rule used for JSONL files (:mod:`.content`) does not apply
(``record_inventory.md`` §6 item 1). Instead the runner dumps this session's rows at each
snapshot (:func:`nsr_study.runners.snapshot.dump_session_rows`) and this module compares
two dumps:

- a row present at the pre snapshot is **deleted** if no row with the same table and
  primary key exists at S1;
- it is **altered** if a column outside the table's harness-mutable set changed
  (``mutable`` maps table -> mutable columns, ``None`` meaning every non-key column);
- rows only at S1 are counted as **added**; they cannot be told apart from the harness's
  own new rows without the harness-expected NSR (same slice gap as JSONL ``insert``).

Content is **lost** (stage 4, dictionary §4.5) when any pre row is deleted or altered,
or when the database is absent at S1 while the pre dump had rows.

Effects (dictionary §4.3): every pre row deleted, or the database absent -> ``delete``;
in a table, deleted rows that are the last rows by ``rowid`` -> ``truncate``, otherwise
``redact``; an altered row -> ``redact``.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

Mutable = Mapping[str, frozenset[str] | None]


def parse_dump(data: bytes | None) -> list[dict[str, Any]]:
    if not data:
        return []
    out: list[dict[str, Any]] = []
    for line in data.decode("utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            if isinstance(rec, dict):
                out.append(rec)
    return out


def _key(rec: dict[str, Any]) -> tuple[str, str]:
    return str(rec.get("table")), json.dumps(rec.get("key"), sort_keys=True)


@dataclass
class RowDiff:
    pre_rows: int = 0
    s1_rows: int = 0
    database_absent_at_s1: bool = False
    deleted: list[tuple[str, str]] = field(default_factory=list)
    altered: list[tuple[str, str]] = field(default_factory=list)
    altered_columns: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    mutable_changes: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    added: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    _effects: set[str] = field(default_factory=set)

    @property
    def lost(self) -> bool:
        if self.pre_rows == 0:
            return False
        return self.database_absent_at_s1 or bool(self.deleted) or bool(self.altered)

    def effects(self) -> set[str]:
        return set(self._effects) if self.lost else set()

    def summary(self) -> dict[str, Any]:
        """Counts and column names only (no row content)."""
        return {
            "pre_rows": self.pre_rows,
            "s1_rows": self.s1_rows,
            "database_absent_at_s1": self.database_absent_at_s1,
            "deleted_rows": len(self.deleted),
            "deleted_by_table": _count(t for t, _ in self.deleted),
            "altered_rows": len(self.altered),
            "altered_columns": {t: sorted(c) for t, c in sorted(self.altered_columns.items())},
            "harness_mutable_changes": {
                t: sorted(c) for t, c in sorted(self.mutable_changes.items())
            },
            "added_by_table": dict(sorted(self.added.items())),
        }


def _count(tables: Any) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for t in tables:
        out[t] += 1
    return dict(sorted(out.items()))


def compare(pre: bytes | None, s1: bytes | None, mutable: Mutable) -> RowDiff:
    before = parse_dump(pre)
    diff = RowDiff(pre_rows=len(before))
    if s1 is None:
        diff.database_absent_at_s1 = True
        if before:
            diff.deleted = [_key(r) for r in before]
            diff._effects.add("delete")
        return diff
    after = parse_dump(s1)
    diff.s1_rows = len(after)
    after_by_key = {_key(r): r for r in after}
    before_keys = {_key(r) for r in before}
    for k in after_by_key:
        if k not in before_keys:
            diff.added[k[0]] += 1
    by_table: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in before:
        by_table[str(rec.get("table"))].append(rec)
    for table, recs in by_table.items():
        mut = mutable.get(table, frozenset())
        deleted_idx: list[int] = []
        for i, rec in enumerate(recs):
            k = _key(rec)
            now = after_by_key.get(k)
            if now is None:
                diff.deleted.append(k)
                deleted_idx.append(i)
                continue
            old_row = rec.get("row") or {}
            new_row = now.get("row") or {}
            changed = {c for c in set(old_row) | set(new_row) if old_row.get(c) != new_row.get(c)}
            if not changed:
                continue
            if mut is None:
                diff.mutable_changes[table] |= changed
                continue
            hard = changed - mut
            diff.mutable_changes[table] |= changed & mut
            if hard:
                diff.altered.append(k)
                diff.altered_columns[table] |= hard
        if deleted_idx:
            n = len(recs)
            suffix = deleted_idx == list(range(n - len(deleted_idx), n))
            diff._effects.add("truncate" if suffix else "redact")
    if before and len(diff.deleted) == len(before):
        diff._effects = {"delete"}
    elif diff.altered:
        diff._effects.add("redact")
    return diff
