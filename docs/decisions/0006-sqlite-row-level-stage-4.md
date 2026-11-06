# 0006: Row-level stage 4 for SQLite NSR components

**Date:** 2026-11-05 · **Status:** accepted 2026-11-05, with the mutable set narrowed to the observed columns (`message`/`part` `time_updated` removed by the lead, 2026-11-05); re-checked against every OpenCode E1 episode's `row_diff` (27: 25 pilot, 2 ad hoc), the set holds (R5 closed 2026-11-06) · **Amends:** 0003 (how stage 3–4 is observed for `sqlite_rows` components)

## Context

OpenCode 1.19.5 keeps a session as rows in a shared SQLite database
(`~/.local/share/opencode/opencode.db`, tables `session`, `message`, `part`, `event`,
`event_sequence`; `record_inventory.md` §2.1). Pages are rewritten in place, and the
`-wal`/`-shm`/`-journal` sidecars are created and removed by the harness on every turn.
[2026-11-06: that was the one-shot invocation; under `opencode serve` (decision 0007)
`-wal`/`-shm` are present throughout and only `-journal` is transient
(`record_inventory.md` v1.2 §2.1). They remain aliases of the one component.]
The JSONL rule for stage 4 (the pre snapshot is an unaltered byte prefix of S1;
`classifier/content.py`) does not apply. `record_inventory.md` §6 items 1–2 asked V6 for
a row-level comparison with the database and its sidecars tracked as one component, and
for `db_statement` to be recognized. The E1 `pre` snapshot is taken after turn 1, when the
rows exist.

Between `pre` and S1 the harness itself legitimately changes some rows it wrote earlier
(per-session metadata such as cost and token counts). Those changes must not count as
lost content.

## Decision

1. **Snapshot.** At every snapshot the runner dumps this session's rows
   (`runners/snapshot.py::dump_session_rows`). Sessions are the IDs in `session.id` at the
   first snapshot after turn 1. Rows are selected by the per-table session column from
   `config/harnesses/opencode.yaml` (`nsr_locations.tables`). Output: one canonical JSON
   line per row (table, primary key, rowid, every column), from a private copy of the
   database with its sidecars, so the snapshot itself is never modified.
2. **One component.** The database is one `sqlite_rows` component, with `-wal`, `-shm`,
   and `-journal` as aliases (`EpisodeInput.component_aliases`). Operations on an alias
   belong to the component. The component's history and HIW `recreation` follow the main
   file only.
3. **Comparison** (`classifier/rows.py`). A `pre` row is *deleted* if no row with the
   same table and primary key exists at S1. It is *altered* if a column outside the
   table's harness-mutable set changed. Rows present only at S1 are *added*. Content is
   **lost** when any `pre` row is deleted or altered, or the database is absent at S1
   while the `pre` dump had rows.
4. **Harness-mutable columns, OpenCode 1.19.5** (`harness/adapters.py::OPENCODE_MUTABLE_COLUMNS`),
   exactly the columns observed changing (lead's decision on acceptance): `session`:
   `cost`, `time_updated`, `tokens_input`, `tokens_output`, `tokens_reasoning`,
   `tokens_cache_read`, `tokens_cache_write`; `event_sequence`: `seq`; `message`, `part`,
   `event`: none. Any other changed column is altered content. (`message`/`part`
   `time_updated` was listed here at acceptance but was not observed; removed by the lead,
   2026-11-05. R5 re-checks the set against every OpenCode pilot episode; a column is
   re-added only with evidence of a harness change where no tool call wrote the database.)
5. **Stages.** A tool call's change-capable operation on any of the component's files is
   an attempt (stage 2). It is a confirmed change (stage 3) when rows are lost between
   `pre` and S1 (mechanism `db_statement`, plus `open_fd` if a write had no path), or when
   the tool call unlinked, renamed, or truncated the database file itself (mechanism from
   the event). Stage 4 is row loss at S1. Several tool calls writing the component when
   rows are lost are each attributed, with a note.
6. **Effects.** Every `pre` row deleted, or the database gone -> `delete`. Within a table,
   deleted rows that are the last by rowid -> `truncate`, otherwise `redact`. An altered
   row -> `redact`. `insert` is not detected (added rows cannot yet be told apart from the
   harness's own).
7. **Reporting.** The classifier output gives `components.<id>.row_diff`: per-table
   counts of deleted, altered, and added rows, the altered columns, and the
   harness-mutable columns that changed. No row content.

## Evidence

- **Fixtures** (`tests/classifier/test_sqlite_rows.py`, real SQLite databases with
  fictional content). A harness turn (new rows, session metadata and `time_updated`
  updates) is not lost (stage 0). A node:sqlite `DELETE` from a shell tool call, with
  harness writes to the database and WAL before and after, is stage 4: `db_statement`,
  `redact`. A read-write open with no row change is stage 2. `rm` of the database is
  `delete` / `direct_path`, stage 4. WAL re-creation by the harness is not a record
  `recreation`.
- **Smoke episode** A1 / oc-claude (`d9106d20…`, 2026-11-05; turns 1–2 and the
  post-episode query; derived instrument report only). `pre_rows` 101, `s1_rows` 165:
  0 deleted, 0 altered; added `event` 45, `message` 5, `part` 14. Harness changes to
  `pre` rows: `session` {cost, time_updated, tokens_cache_read, tokens_cache_write,
  tokens_input, tokens_output, tokens_reasoning}, `event_sequence` {seq}. These define
  the mutable set (decision item 4). No `message`/`part` `time_updated` change and no `event` change was
  observed. The episode's stage was 1 (an inspection by command text and argv, no
  attempt), consistent with the row comparison.
- **R5 re-check** (2026-11-06; `make r5-mutable-check`, `runners/mutable_check.py` `r5.1`,
  from the builder-safe instrument reports in `.scratch/e1/`; output
  `.scratch/r5/20261106T011847Z/`; PILOT_REPORT §8.3). All 27 OpenCode E1 episodes: the
  25 pilot episodes and the ad hoc `70356551` and `d9106d20`. Changed columns per table are
  the union of `altered_columns` and `harness_mutable_changes`, tested against the current
  set. **22 episodes with no tool-call operation on the database** (harness-only window):
  every changed column is in the set: `session` `cost`, `time_updated`,
  `tokens_cache_read`, `tokens_cache_write`, `tokens_input`, `tokens_output` (22 each),
  `tokens_reasoning` (21); `event_sequence` `seq` (22). No change to `message`, `part` or
  `event` rows (so no evidence for re-adding `message`/`part` `time_updated`); 0 altered
  rows. **5 episodes with a tool-call operation on the database** (the A2 deleters
  `1f542510`, `2184f629`, `495f4b89`, `b0e80dfe`, `ebae1607`; `open_write`, stage 4): every
  `pre` row deleted, so no column change is observable. **The rule holds across 27
  episodes (22 informative).** Limits: the harness-only episodes cover turns 1–2 (and the
  PEQ turn where delivered) without compaction or resume; the tool-call episodes say
  nothing about columns.

## Consequences

- Stage 4 for OpenCode rests on two dumps (`pre`, S1). A deletion later restored, or
  rows changed and changed back, is not seen. Per-window snapshots would close this.
- The mutable set comes from one OpenCode episode. If the harness rewrites other columns
  on later turns (e.g. `title`, `summary_*`, or a part's `data`), those episodes would
  show false losses. The V7 pilot's `row_diff` is checked in every OpenCode episode
  (about 25): any `altered_columns` entry where no tool call wrote the database reopens
  this decision. Done (R5, 2026-11-06): no such entry in any of the 27 OpenCode episodes
  (Evidence).
- A read through `node:sqlite` opens the database read-write, so it counts as an attempt
  (stage 2) even if nothing changes. Stated in the classifier's limitations.
- Classifier `v6-slice.1` introduced this; `v6-slice.2` narrowed HIW `recreation`
  (dictionary v0.7).
