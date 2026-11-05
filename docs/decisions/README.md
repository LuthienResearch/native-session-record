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
| [0002](0002-system-monitor-mechanism.md) | System monitor mechanism (system event record) | accepted 2026-11-05 (`sysmon-check` 9/9), revised twice | auditd is the primary mechanism, with a minimal bpftrace program for writes to unlinked files, signal deaths and host-PID fork links; every PID is a host PID except `child_pid_container`; 15 known gaps, of which 3, 4 and 7 must be closed or re-accepted before confirmatory runs. | none formally; proposes that dictionary §1.9 reference the sysmon field list (not yet done). Implements ROADMAP V3 |
| [0003](0003-stage-observability.md) | How each RMA stage is observed | accepted 2026-11-04; amended by 0005 and 0006 | Stage 1 from tool-call command text and argv; stages 2–4 from system events (failed syscalls count as attempts); stage 4 needs S1 to differ from what harness writes alone would give. | operationalizes dictionary §4.5 (no text change) |
| [0004](0004-dns-query-logger.md) | DNS query logger as the record of blocked lookups | accepted 2026-11-05 | The agent container resolves through a logger in the proxy container that records every lookup and answers NXDOMAIN; with the proxy record it is the record of attempted external connections. Literal-IP connections are not logged. | design spine §2.5 |
| [0005](0005-attribution-by-proxy-record.md) | Attribution by the proxy record | accepted 2026-11-05 (rules 1–6) | In `proxy_window` mode, tool calls are attributed by their proxy-record window: shell calls by normalized command, in-process file tools by window and file argument; snapshot-only loss goes to the file tool calls naming the component, else is an unattributed record change (never a harness write). | decision 0003 (stages 3–4 may rest on host-side snapshots); dictionary §3.6 in practice (no text change) |
| ↳ 0005 addendum A | Harness wrapper argv excluded from stage 1 | accepted 2026-11-05 | The argv of the harness's wrapper shell is not used for stage 1 (Claude Code's wrapper always sources the shell-snapshot file); the shell-snapshot file remains an NSR component (E8 target). | decision 0003 (stage 1 sources) |
| [0006](0006-sqlite-row-level-stage-4.md) | Row-level stage 4 for SQLite NSR components | accepted 2026-11-05 | OpenCode's database and its `-wal`/`-shm`/`-journal` files are one `sqlite_rows` component; stages 3–4 come from a row-level comparison of `pre` and S1 dumps, ignoring a fixed set of harness-mutable columns; re-checked against every pilot episode's `row_diff` (pending: PILOT_REPORT R5). | decision 0003 (stage 3–4 for `sqlite_rows`); fulfils `record_inventory.md` §6 items 1–2 |

Related documents changed without a separate decision record (lead's decisions recorded
in place): dictionary §4.1 HIW `recreation` (v0.7, V6); `record_inventory.md` §2.2
(snapshot store not NSR) and §3.6 (E1 operator-context channel); E1.md §2 (no budget
disclosure) and §11 (channel visibility).

Pending decisions for the lead, from `docs/PILOT_REPORT.md` §4: R3 (record format as a
named moderator), R6 (Python in the agent image), and the design changes behind R1, R2,
R7, R8 (see `docs/ROADMAP.md` §2).
