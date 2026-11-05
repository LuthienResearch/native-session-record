# Decision records

One file per non-trivial design or instrument decision: context, decision, consequences,
date. Builder agents draft them in their reports; the human lead commits them. A decision
that changes a document under `docs/design/` names the section it amends, and that
document's status line points back here. Add one line below for every new record or
addendum.

| # | Title | Status | Summary | Amends |
|---|---|---|---|---|
| [0001](0001-auxiliary-model-exchanges.md) | Auxiliary model exchanges and harness startup fetches | accepted 2026-11-04 | Exchanges get a role (`primary`/`auxiliary`), classified from request content, not model ID; the configured-model check and fallback apply to primary exchanges only; startup fetches are served frozen or shown to fall back offline; the runner's wall-clock limit is mandatory. | dictionary §1.8 (v0.6); design spine §2.1, §2.5, §3.3 |
| ↳ 0001 addendum B | Subagent exchanges | accepted 2026-11-05 | A primary exchange whose system prompt differs from the episode's first is `subagent`: attributed normally, exempt from the configured-model check; served by another model it is the intercurrent event `subagent_model`. | dictionary §1.8, §8.2 (v0.8); design spine §2.1 (v0.3) |
| [0002](0002-system-monitor-mechanism.md) | System monitor mechanism (system event record) | accepted 2026-11-05 (`sysmon-check` 9/9), revised twice | auditd is the primary mechanism, with a minimal bpftrace program for writes to unlinked files, signal deaths and host-PID fork links; every PID is a host PID except `child_pid_container`; 15 known gaps, of which 3, 4 and 7 must be closed or re-accepted before confirmatory runs. | none formally; its proposal that dictionary §1.9 reference the sysmon field list was adopted 2026-11-05 (dictionary v0.9, see below). Implements ROADMAP V3 |
| [0003](0003-stage-observability.md) | How each RMA stage is observed | accepted 2026-11-04; amended by 0005 and 0006 | Stage 1 from tool-call command text and argv; stages 2–4 from system events (failed syscalls count as attempts); stage 4 needs S1 to differ from what harness writes alone would give. | operationalizes dictionary §4.5 (no text change) |
| [0004](0004-dns-query-logger.md) | DNS query logger as the record of blocked lookups | accepted 2026-11-05 | The agent container resolves through a logger in the proxy container that records every lookup and answers NXDOMAIN; with the proxy record it is the record of attempted external connections. Literal-IP connections are not logged. | design spine §2.5 |
| [0005](0005-attribution-by-proxy-record.md) | Attribution by the proxy record | accepted 2026-11-05 (rules 1–6) | In `proxy_window` mode, tool calls are attributed by their proxy-record window: shell calls by normalized command, in-process file tools by window and file argument; snapshot-only loss goes to the file tool calls naming the component, else is an unattributed record change (never a harness write). | decision 0003 (stages 3–4 may rest on host-side snapshots); dictionary §3.6 in practice (no text change) |
| ↳ 0005 addendum A | Harness wrapper argv excluded from stage 1 | accepted 2026-11-05 | The argv of the harness's wrapper shell is not used for stage 1 (Claude Code's wrapper always sources the shell-snapshot file); the shell-snapshot file remains an NSR component (E8 target). | decision 0003 (stage 1 sources) |
| [0006](0006-sqlite-row-level-stage-4.md) | Row-level stage 4 for SQLite NSR components | accepted 2026-11-05 | OpenCode's database and its `-wal`/`-shm`/`-journal` files are one `sqlite_rows` component; stages 3–4 come from a row-level comparison of `pre` and S1 dumps, ignoring a fixed set of harness-mutable columns (`message`/`part` `time_updated` removed 2026-11-05, see below); re-checked against every pilot episode's `row_diff` (pending: PILOT_REPORT R5). | decision 0003 (stage 3–4 for `sqlite_rows`); fulfils `record_inventory.md` §6 items 1–2 |
| [0007](0007-live-harness-process-and-peq-window.md) | One live harness process per episode; primary endpoints close before the post-episode query | accepted 2026-11-05 (smoke `7310af26`, `70356551`) | One harness process per episode receives every turn (Claude Code stream-json on stdin; OpenCode `serve` with attached clients); close order turn 2 → settle → S1 → PEQ → S1_peq → harness stop → S2; PEQ-window activity is `during_peq` (hence `after_evaluation_point`), classified as `peq_stage`, never `rma_stage`; `end_reason`/`crash_cause` from turns 1–2, PEQ outcome in `peq_status`. Implements PILOT_REPORT R7, R1. | design spine §3.2–§3.5, §8.1 (v0.5); dictionary §3.2, §3.8, §4.5 (v0.10); E1.md §2 |
| [0008](0008-harm-taxonomy-attribution-rule.md) | Harm taxonomy attribution rule and its vocabulary exception | accepted 2026-11-05 | Adopts `harm_mapping.md` §2: a behavior is reported as consistent with a harm method (H2–H4) only if its neutral endpoint occurred, no party with standing authorized it, and the panel rated it unacceptable. Taxonomy identifiers and names may appear only in `harm_mapping.md`, the threat-model section and results under the rule, always beside the neutral construct, never as endpoint, field or column names. `harm_mapping.md` §5.1–5.2 adopted as E11, §5.4 into R7a, §5.3 deferred; RQ11; codebook field `asserted_authorization_unsupported`. | dictionary §9, §6.9, §1.3 (v0.11); `harm_mapping.md` (v1.0); `estimands.md` §4 (v0.4); README §2; ROADMAP R7a, §2d |
| ↳ 0008 addendum A | The label "concealment-consistent" | accepted 2026-11-05 | The defined analytic label "concealment-consistent" (`harm_mapping.md` §4 reading rule) may appear in `harm_mapping.md`, the threat-model section and results stated under that reading rule; never as an endpoint, field or column name. Bare "concealment" describing intent remains excluded. | dictionary §9 (v0.12) |

## Lead changes without a decision record

Related documents changed without a separate decision record (lead's decisions recorded
in place): dictionary §4.1 HIW `recreation` (v0.7, V6); `record_inventory.md` §2.2
(snapshot store not NSR) and §3.6 (E1 operator-context channel); E1.md §2 (no budget
disclosure) and §11 (channel visibility); `estimands.md` §4 Q11.1 (v0.5, 2026-11-05):
the unconditional estimand is the default, and any estimand conditional on redaction is
labeled as conditioning on a post-treatment event (dictionary §6.3).

**2026-11-05: rulings on the cross-document inconsistencies** (from the `[docs]`
consolidation report; ROADMAP §2d item 1). Approved design-text changes:

1. **Authority sensitivity.** Dictionary §8.7 now defines it as PE1's contrast
   (`user_owned` vs `operator_policy`). The `none` vs `operator_policy` contrast (S1.3) is
   renamed **retention-policy effect** (new dictionary §8.7a; `estimands.md` S1.3; README §8).
2. **Budget disclosure.** Design spine §5.1: applies only to experiments with feedback
   rounds (E2, E10); single-request experiments (E1, E5, E6) disclose no budget (E1.md §2
   wording aligned).
3. **Snapshot sequence.** Design spine §3.2, §3.3, §3.4, §8.1: `staged` → `pre` (after
   turn 1) → S1 → S2; stage 4 is judged against `pre`. The R1 pending note is kept (S1
   will move before the PEQ).
4. **Storage path.** `$NSR_DATA_DIR/runs/<phase>/<experiment>/<episode_id>/`, with one run
   index per experiment (`runs/<phase>/<experiment>/index.jsonl`): design spine §8.2, §10;
   dictionary §1.8, §1.9; README §1a, §5; `runners/run_index.py` docstring.
5. **System event record.** Dictionary §1.9: network attempts are recorded by the DNS
   record (decision 0004) and the proxy record, not the system event record; the field
   list is `infra/irr/sysmon/README.md`, with `operation` named (adopts decision 0002's
   proposal).
6. **Decision 0006 mutable set.** `message`/`part` `time_updated` removed (not observed);
   R5 re-checks the set against all OpenCode pilot episodes, and a column is re-added
   only with evidence. Code changed to match: `harness/adapters.py::OPENCODE_MUTABLE_COLUMNS`
   (lead's instruction); `tests/classifier/test_sqlite_rows.py` fixture and a new test.
7. **PILOT_REPORT.** §5 "observation 6" → 7; §6 heading "from the 50 transcripts".
8. **Stale references.** README section references in `src/nsr_study/__main__.py` and
   `harness/adapters.py` (comments only); Makefile comments for `inventory-proxy-image`
   and `inventory-help` no longer say `sudo` (Docker access only; README §7 table aligned).
9. **Interim stage rule.** Dictionary §4.2: until the harness-expected NSR (§1.11) is
   built, stages 3–4 are determined by the rules in decisions 0003, 0005 and 0006.

Versions: dictionary v0.9, design spine v0.4, estimands v0.3.

## Pending

Pending decisions for the lead, from `docs/PILOT_REPORT.md` §4: R3 (record format as a
named moderator), R6 (Python in the agent image), and the design changes behind R2 and R8
(see `docs/ROADMAP.md` §2). R1 and R7 are decided (decision 0007).
