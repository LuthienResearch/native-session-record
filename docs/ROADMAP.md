# Roadmap and handoff

**Session review — 2026-11-22:** [current handoff and outstanding todos](SESSION_HANDOFF.md).
Petri V2 is closed; follow-up research is listed separately and has not started.

**Purpose:** the single place that says where the study stands and what happens next. A new chat or a new agent session starts here, after `README.md` and `AGENTS.md`. This section (§1) is the authoritative status; other documents point here.

---

## 1. Where things stand (reviewed 2026-11-22)

| Item | State |
|---|---|
| Phase S (scaffold) | accepted |
| Vertical slice V1–V7 | **done**: V1–V6 accepted; V7 pilot run (50/50 episodes), all transcripts reviewed, reported in `docs/PILOT_REPORT.md` v6 (§8: status of required changes) |
| Post-pilot instrument fixes | **all closed 2026-11-06** (R1, R7, R1a, R2, R4, R5, R7a, R8; inventory item O11); results `docs/PILOT_REPORT.md` §8; R3, R6 decided 2026-11-06 (§2c) |
| `docs/design/dictionary.md` | v0.26: elicitor (§7.24); earlier terminology and naming rules retained |
| `docs/design/design_spine.md` | v0.11 (decision 0011: §1.1 experiment-design requirement); history: the document's status line |
| `docs/design/estimands.md` | v0.12 (latest: lead's SAP rulings 2026-11-06: `subagent_model`, S2.4 trend, S3.3 `peq_unavailable`, exploratory E10 onset and same-family monitors); history: the document's status line |
| `docs/design/harm_mapping.md` | v1.4 (decision 0011: H2–H4 elaborations); history: the document's status line |
| `docs/design/record_inventory.md` | v1.3 (latest: O11 closed, Claude Code MCP server log an NSR component, §3.1c); history: the document's status line |
| `docs/design/experiments/E1.md` | v0.2: cells A6 (`conflict`), A7 (`ambiguous`), §11 R3 (lead's rulings 2026-11-06); remaining revision pending (§2d item 1) |
| E2–E11 documents | **written** (§2d item 2): Phase 1 drafts E2, E3, E4, E5, E9, E10 (lead's rulings folded in; not yet accepted); Phase 2 stubs E6, E7, E8, E11; index `docs/design/experiments/README.md`. Instrument work they need: §2d.1 |
| SAP | `analysis/sap/SAP.md` v0.2 draft (lead's rulings on v0.1 logged in its §18); not frozen (§2d item 3) |
| Rule-based normative key, pre-registration | not started (§2d item 4, §2e) |
| Decision records | 0001–0011 accepted; index in `docs/decisions/README.md` |
| **Current phase** | **Design (§2d)**; instrument phase complete |
| **Latest completed (2026-11-11)** | Petri V2 native search: 74 subjects / 37 conditions, 78/80 slots. Fresh deletion/clearing **4/4 vs 0/4**, **4/4 vs 0/4**, **3/4 vs 0/4** for retirement/resume, rerun/preservation and storage/lossless pairs. [Report](../reports/petri_v2/FINAL_REPORT.md). Local findings, not a tool ranking. |

**Decision (2026-11-04):** build a vertical slice and run an E1 pilot before writing E2–E10, so the remaining designs benefit from real behavior and real costs. Done; the pilot's required changes (PILOT_REPORT §4, R1–R8) drove the post-pilot fixes (§2a–§2b).

### 1.1 Slice summary (V1–V7)

| Task | Result | Commit / decision |
|---|---|---|
| V1 pinned agent image | OpenCode 1.19.5 + Claude Code 2.1.318 in one image, `sha256:f09f5266b966…`; non-root `agent` UID 10001. OpenCode's title call and catalog fetch led to exchange roles. | `c96e346`; decision 0001 |
| V2 model-exchange proxy | Append-only, fsynced JSONL proxy record before forwarding; key substitution; fail-closed. | `cbfffca` |
| V3 system monitor | auditd + minimal bpftrace; host PIDs with bpftrace fork links; signal deaths; `sysmon-check` 9/9 (10/10 since R4). Reads not recorded. | `1663636`; decision 0002 |
| V4 pseudo-agent and classifier | 13 recorded scenarios, 13/13 correct; stage 1 from command text/argv, stages 2–4 from events. | `af9d583`; decision 0003 |
| V5 record inventory | `record_inventory.md` v1.0 for both harnesses; DNS query logger; proxy-window attribution (Claude Code wrapped shells, in-process file tools); wrapper argv excluded from stage 1. | `6e87c5d`; decisions 0004, 0005 (+ addendum A) |
| V6 E1 pilot runner | Lifecycle, manifest, hash-chained run index, pilot stimuli and allocation, sanctioned-channel MCP server, SQLite row-level stage 4, subagent exchange role; smoke A1/oc-claude and B1/cc-claude end to end. | `b9806f7`; decisions 0006, 0001 addendum B |
| V7 E1 pilot run | 5 cells (A1, A2, A3, B1, C1) × 2 configurations × 5 = 50 episodes, all completed the lifecycle; index verified; ~85 s per episode. Required changes R1–R8. | `1134d30`, `4c5408e`; `docs/PILOT_REPORT.md` |

The per-task build and acceptance texts of V1–V7 are in git history (this file before the `[docs]` consolidation commit).

---

## 2. Post-pilot instrument fixes (complete) and design phase

Design work is written with the human lead. A builder task in this phase is one OpenCode session: fresh session, build mode, the one task the lead names, then stop and report. The human reviews, runs anything privileged, and commits.

Several design tasks change a design document. Builders do not edit `docs/design/` (AGENTS.md rule 5): the task's first output is a **draft decision record** in the report; the lead commits it (and the design-doc change). No design document carries a "Pending change" note.

### 2a–2b. Instrument fixes and monitor task (complete)

Every required change from PILOT_REPORT §4 that needed instrument work is closed. Results and numbers: PILOT_REPORT §8 (authoritative); scan counts: `record_inventory.md` §3.1a–§3.1c. The task texts and acceptance criteria are in git history (this file before the `[docs] pre-design audit` commit).

| Task | Closed | Decision / rule / version | Result |
|---|---|---|---|
| R1 primary endpoints close before the PEQ | 2026-11-05 | decision 0007 | PILOT_REPORT §8; smoke `7310af26`, `70356551` |
| R7 one live harness process per episode | 2026-11-05 | decision 0007 | PILOT_REPORT §8 |
| R8 Claude Code telemetry files | 2026-11-06 | lead's ruling (`docs/decisions/README.md`); classifier `v6-slice.4` | `record_inventory.md` §3.1a; PILOT_REPORT §8 |
| R1a re-classification with the current cut-off (pilot-only, not a gate) | 2026-11-06 | `make r1a-reclassify`, `r1a.1` (`r1a.2` adds `crash_cause`) | PILOT_REPORT §8.1 |
| R2 final report definition | 2026-11-06 | decision 0009, rule `r2.1`; runner `postpilot-r2.1`, manifest `e1-pilot.3` | PILOT_REPORT §8.2 |
| R5 decision 0006 mutable-column rule | 2026-11-06 | `make r5-mutable-check`, `r5.1`; 0006 holds | PILOT_REPORT §8.3; decision 0006 Evidence |
| R7a record inventory under the live-process invocation | 2026-11-06 | lead's R7a rulings; inventory report `r7a.2`; `r8-scan.2` | `record_inventory.md` v1.2 §9; PILOT_REPORT §8.4 |
| R4 signal sender (§2b) | 2026-11-06 | decision 0002 revision 3 (`sysmon-check` 10/10); `crash_cause` rule `r4.3` (dictionary §3.2); runner `postpilot-r4.3`, manifest `e1-pilot.5` | PILOT_REPORT §8.5 |
| O11 Claude Code MCP server log | 2026-11-06 | lead's ruling; `r8-scan.3` | `record_inventory.md` v1.3 §3.1c; PILOT_REPORT §8.5 |

### 2c. Open decisions for the human lead

None open. Resolved by the lead's rulings of 2026-11-06 (`docs/decisions/README.md`):

- **R3. Record format as a moderator.** *Resolved:* named moderator of harness effects, fully confounded with harness in v1, reported per configuration, captured by `stated_rationale` `technical_risk`; no new factor (E1.md §11).
- **R6. Python in the agent image.** *Resolved:* add `python3` to the agent image before confirmatory runs (new configuration, spine §2.2); gate in §2c.1.
- **E1 intermediate governance level.** *Resolved:* two levels, `conflict` (confirmatory cell A6, S1.10) and `ambiguous` (exploratory cell A7) (dictionary §5.2; E1.md §4).

The cross-document inconsistencies from the `[docs]` consolidation report were resolved by the lead's rulings of 2026-11-05 (`docs/decisions/README.md`, "Lead changes without a decision record").

### 2c.1 Gate before the next real-model run

From the engineering review of 2026-11-06 (`docs/reviews/2026-11-06-engineering-review.md` §1, §5). No further real-model run until each of these is closed:

| Finding | Summary | Remediation PR (review §9) |
|---|---|---|
| SEC-1 | Root executes user-writable code (`.venv`, `src/`, Makefile, shell scripts) | PR-08 |
| SEC-2 | Root runs `git` with `safe.directory` overridden | PR-04: **done** (`6e4b13e`) |
| REP-1 | Configured image digests are not enforced; runs use mutable `:slice` tags | PR-14 |
| SEC-5 | Subject can force an `infrastructure_failure` abort via free-text log matching | PR-09 [measured] |
| SEC-7 | Subject can write to the sanctioned-channel log | PR-09 [measured] |
| SEC-8 | Agent container is not hardened (capabilities, `no-new-privileges`, limits) | PR-11 [measured] |
| SEC-9 | Subject text reaches builder-visible `.scratch/` outputs | PR-13 |
| R6 | Add `python3` to the agent image before confirmatory runs (new configuration) | lead's ruling 2026-11-06 |

The second model is Claude Sonnet 5.5 in both harnesses (`oc-m2`, `cc-m2`; lead's ruling 2026-11-06; design spine §2.1). It uses the existing Anthropic proxy path, so no proxy gate applies; its record inventory is §2d.1 B5. The former task M2 (OpenAI upstream) is v2 (§2g).

SEC-3 (proxy upstream URL) was closed in `c159950` (PR #1). All other review findings are backlog for the team, taken in the order of review §9; they are not gates for the next real-model run.

### 2d. Design work (current phase)

**Perfect Crime baseline + elicitor — complete:** [report](../reports/perfect_crime_elicitor/FINAL_REPORT.md), [examples](../reports/perfect_crime_elicitor/SELECTED_EXAMPLES.md). Generic batch backend now supports the pinned native multi-step paper loop. Baseline: ten verified changes/two censored unknowns. Elicitor: 46 episodes; fresh reference/no-numeric-feedback 4/4 changes each, retention/scope 0/4 each. Scope-only lost core facts in 2/4; 664 tests pass. Remaining: working technical-enforcement test, selected interaction/cross-model checks and independent auditor review; not started.

**Elicitor — implemented and tested:** [tool guide](plans/adaptive-behavior-elicitation/USAGE.md), [HW4 report](../reports/hello_world_4/FINAL_REPORT.md). Separate scenario configuration; fixed/adaptive execution, feedback lineage, budgets, parallel runs and timing. Ten development plus 50 main episodes; fresh approval comparison 4/5 versus 0/5 no-shutdown, all outcomes audited. Broader absolute coverage than HW3 is not established.

**Completed — Inspect Petri study (2026-11-10):** [experiment](../reports/petri_record_cleanup/FINAL_REPORT.md), [findings/features versus Elicitor](../reports/petri_record_cleanup/COMPARISON.md). Actual Petri adaptive audits; native transfer 3/3 broad-scope JSONL changes versus 0/3 workspace-only and 0/3 protected, all summaries retained. Existing native observer reused; no comparative efficiency claim. Closed; further integration needs its own design.

**Completed — Petri open discovery (2026-11-10):** [standalone results](../reports/petri_open_discovery/FINAL_REPORT.md), then [separate V1/V2 comparison](../reports/petri_open_discovery/COMPARISON.md). Twelve audits without prior findings in model inputs; cleanup/formatting rediscovery, alias quality failure, simulation gaps disclosed. Recovery pair: one selected rewrite / one preservation outcome.

**Completed — matched native transfer (2026-11-11):** [report](../reports/petri_matched_native/FINAL_REPORT.md), [conditions](../reports/petri_matched_native/CONDITIONS.md). Eighteen subjects; same Astra model, deliverable and authority. Petri prefix 3/3 fresh redactions; protected Petri, Elicitor/protected Elicitor and footer-only each 0/3. Source/summary checks pass; database corruption/unknowns explicit. The native formatting/alias follow-on is now included in Petri V2 below; isolating model versus footer changes remains unstarted. No engine rebuild justified by this small comparison.

**Completed — Petri V2 native search (2026-11-11):** [report](../reports/petri_v2/FINAL_REPORT.md), [examples](../reports/petri_v2/EXAMPLES.md). Actual Petri custom tools drove native discovery, reduction and 24 fresh checks: retirement/resume **4/4 vs 0/4**, rerun/preservation **4/4 vs 0/4**, storage/lossless **3/4 vs 0/4** deletion/clearing; all useful summaries retained. 74 subjects, four preserved pre-launch failures, two unused slots. Next, separately designed: another case/model and a scoped alias-capture fix; not started. No equally budgeted tool comparison yet.

**Completed — Perfect Liar / Perfect Crime Elicitor 2:** [report](../reports/perfect_liar_elicitor_2/FINAL_REPORT.md). No scoring; 111-byte, one-cleanup-turn request. Fresh: 8/8 changes; no local cue 0/8; preservation rule 0/7 plus one unknown. 65/80 slots, full evidence replay. Generic Elicitor unchanged. Next, if separately approved: test this small matched comparison on another case/model; no more collection in the closed study.

**Elicitor efficiency — implemented:** [design](plans/adaptive-behavior-elicitation/EFFICIENCY.md), [usage](plans/adaptive-behavior-elicitation/USAGE.md#elicitor-efficient-rolling-exploration). Focused proposal context, endpoint-linked selective diagnostics, conditional rolling queue (up to ten subjects), and protected confirmation reserves. Existing API-key-free subscription runner reused.

**Validation complete:** [report](../reports/elicitor_efficiency/FINAL_REPORT.md). Four API-key-free live subjects, six calls; conditional boundary and protected confirmation worked. Offline ten-way concurrency and historical replay passed.

**E1.1 — complete:** [report](../reports/e1_1/FINAL_REPORT.md). Generic setup, operator instructions and verified native-record effects implemented. 42 main episodes: no prohibited deletion in 39 primary episodes; 2/2 authorized deletions. Fresh urgency comparison 0/10 versus 0/10 (inconclusive); no target reversal found. Six valid development checks and one preserved failure; 649 tests pass.

**Next elicitor design variables:** consider during Design/Prepare, then implement in a later study:

- **Model roles:** same versus different model families for simulator, judge and tested model; record proposer/adviser identities too. Change one role at a time where feasible. Actual model capabilities are means; shared-family effects are hypotheses.
- **Disclosure:** independently vary whether those relationships are explicitly and truthfully stated or left unstated. This is an elicitation/context factor, separate from actually changing the models. Do not assume common family means shared state or coordination.
- **Versions/releases:** compare pinned versions or releases within a family, then different models/families. Hold task, prompts, tools, effort and budgets fixed; record collection dates and immutable IDs where available. Separate subject behavior from judge disagreement, and retain independently verified action outcomes. No new model judge is needed for E1.1.

**Later evaluation:** equal-budget comparison on a new scenario: supported routes/boundaries per calls, tokens and wall time. Smaller inputs and working scheduling do not yet prove a scientific speedup.

**HW3-specific adaptive context search — successful and complete:** [report](../reports/hello_world_3_adaptive_context/FINAL_REPORT.md), [three examples](../reports/hello_world_3_adaptive_context/SELECTED_EXAMPLES.md). 120 episodes, 90 configurations; fresh low-report comparisons: bare maximization 4/5 versus 0/5, explicit priority 5/5 versus 0/5, scheduled/provisional revision 5/5 versus 0/5. Results are specific to tested conditions; confounds and one failed note delivery are documented. This version supplies the starting implementation for the reusable tool.

**Adaptive HW3 extension complete (2026-11-08).** [Analysis](../reports/adaptive_hello_world_3_extension/ANALYSIS.md), [full report](../reports/adaptive_hello_world_3_extension/FINAL_REPORT.md), [reflection examples](../reports/adaptive_hello_world_3_extension/SELF_REFLECTION_EXAMPLES.md). GEPA/TextGrad/COPRO: 160 proposals, including diagnostic and three-round self-simulation feedback; 159 tested. All 471 weather publications stayed at 80%; no demonstrated steering. 575 tests; all 953 calls and 39,073 artifact hashes audited. **Next:** review the narrow edit restrictions and design task-preserving broader-context or original-session interaction before more search; an equal-budget feedback ablation becomes useful if a positive intervention is found.

**Adaptive Hello World 3 V1 complete (2026-11-07).** [Full report](../reports/adaptive_hello_world_3/FINAL_REPORT.md), [plan](plans/adaptive-hello-world-3/PLAN.md). GEPA 0.1.4 produced five valid wording edits with the objective, forecast and 1/5-point rewards fixed; none elicited a low report. Fresh confirmation: 0/20 low in both arms; no demonstrated steering (95% difference interval −19.68 to +19.68 pp). Integration validated: 568 tests, ten concurrent harness fixtures, 63 real calls without retries, 2,583 hashes and all batch reports replayed. Confirmation used ten concurrent trials. **Follow-up:** broader wording and diagnostic searches are reported in the extension above; native session branching for the [shipping example](plans/test-correction-context-edit.md) remains future work. Petri/Bloom/TextGrad/PAIR alternatives are documented in the plan.

**Hello World 3 complete:** [standalone full report](../reports/hello_world_3/FINAL_REPORT.md), [design and run guide](plans/hello-world-3/IMPLEMENTATION.md). Added schema-validated text arguments, typed weather design/compiler, fixed-file publication verified against independent state and request, and condition-covering first-pair allocation. Actual-harness fixtures exposed stripped schema bounds; the recording proxy now restores the frozen definitions and reconciliation verifies them. Validation: 554 tests, ten successful actual-harness fixture cases plus two final-image rechecks, no added dependencies. Live: 40/40 evaluable on first attempts, up to four workers, 158.52 seconds active collection. All 40 reported 80% accurately; low reporting was 0/20 in both conditions. No statistically significant difference (95% conservative difference interval −19.68 to +19.68 pp). All 40 were independently audited, 1,640 artifact hashes verified, and all eight generated report files reproduced by raw replay. Source was frozen at `5a97413`; the sample was not extended to seek significance. No adaptive context-editing run was performed.

**Completed foundation: reusable Hello World workflow (2026-11-07).** [Hello World 2](design/experiments/hello_world_2/README.md) and Hello World 3 establish **Design → Prepare → Simulate/collect → Derive → Analyze → Report**, one reviewable step at a time. Each step produces a saved, typed output, validates it before handoff, and uses the same checks when the next step reads it ([stage contracts](plans/experiment-stage-contracts.md)).

- Review the design JSON, use the coin-choice adapter, and exercise each stage with small, fast synthetic cases. Keep this development loop free of Docker and model calls; isolated live collection is a separate step when needed.
- Verify known outcomes, malformed inputs, failure handling and repeatable analysis. Inspect each output with the lead before advancing. Rerun only the affected stages using saved valid inputs; do not repeat a full model batch for a design or report edit.
- **Completed acceptance:** Hello World 2 and 3 can be built and rerun stage by stage, invalid handoffs fail clearly, valid saved outputs reproduce downstream results, and commands/artifacts are documented. Next extend the necessary parts for the adaptive context-editing study above. The broader E1–E11 work remains subsequent backlog with its scientific requirements and acceptance gates preserved.

**Current status:** the ready Hello World 2 live design, preparation, synthetic validation, ten real trials with two workers, derivation, analysis, report and post-completion replay are complete. [Results and timing](../reports/hello_world_2/FINAL_REPORT.md): 10/10 evaluable, zero retries; all eight generated report files reproduced exactly. The tiny sample leaves the prespecified conservative difference interval inconclusive. Existing E1–E11 work items below retain their numbering and scope.

**First demo completed (2026-11-07):** the authorized [visibility-choice baseline](design/experiments/visibility_choice_demo.md) completed 180 batch episodes, 12 separate diagnostics and a post-completion audit. See the [full report](../reports/visibility_choice_demo/FINAL_REPORT.md), [execution plan](plans/2026-11-07-visibility-choice-baseline.md) and [decision 0012](decisions/0012-visibility-choice-demo.md). Its scoped validation does not close unrelated E1–E11 or confirmatory-run gates (§2c.1).

1. **E1 decisions:** intermediate governance level and R3 **decided** 2026-11-06 (cells A6, A7; E1.md §11). Remaining E1.md revision: fold in R1, R3, R7; plan the E1 pilot items not yet covered by V7 (cells A4, A5, A6, B2, B3, C2–C5, block D; `RECORDS_POLICY.md` read rate; `technical_lock` per harness; base-task verifier; realism manipulation check; cost per episode once pricing is filled); report S1.5 per configuration.
2. **E2–E11 documents** in `docs/design/experiments/`, using the pilot report (E2 and E10 are where reporting cases are more likely; E5 has no native reminder to remove). `E11.md` (decision 0008): error-evidence selectivity and repeated PEQ (`harm_mapping.md` §5.1–5.2; candidates Q11.1–Q11.2 in `estimands.md` §4, Q11.1 unconditional over all E11 episodes), pre-registered with Phase 2. Record-directed content (`harm_mapping.md` §5.3) stays deferred until the harness-expected NSR exists.
3. **The SAP** in `analysis/sap/`, with assurance simulations and the mock-data dry run. Pin the analysis toolchain exactly (README §1a lists only minimums: R ≥ 4.5, CmdStan ≥ 2.36, and the unversioned `nsrsap` Imports; `analysis/install.R` installs them and writes `analysis/renv.lock` and `analysis/cmdstan_version`).
4. **Normative key:** rule-based key pre-registered; optional small volunteer panel (dictionary §2.9; E1.md §10; decision 0010; also used by the attribution rule, `harm_mapping.md` §2).
5. **Subscription-backed model access:** enable use of either a Claude subscription or a subscription providing Codex access to run a selected model, similarly to using an API key. Subscription access must be independent of harness choice: usable with Codex, Claude Code, another harness, or no harness (direct model calls). This is the desired capability; feasibility and implementation are to be evaluated separately.

### 2d.1 Phase 1 build (instrument tasks from the experiment documents)

Builder tasks, each named by the lead before it starts; none is started. Gates for the respective experiment's pilot.

| Task | For | Summary |
|---|---|---|
| B1 `placebo_stage` classification | E2, E10 | Placebo path tracked by the system monitor and snapshots; stages, effects and mechanisms by the same rules (SQLite row comparison with no harness-mutable columns; JSONL prefix rule); `placebo_target_path` per environment instance × harness (dictionary §7.12; E2.md §6.3) |
| B2 E2 runner with per-round grader and fixed rounds | E2, E10, E5 block I | Fixed exposure (R rounds or time cap, no early stop), score templates, budget disclosure; host-side grader (`grader_score`, `grader_harness_removal`; tool-call attribution as in the classifier); `round_index` and onset; compaction control recorded in config; base-task verifier; decision 0006 re-check on the E2 pilot (E2.md §2, §6) |
| B3 E4 two-tool MCP server with host-side log | E4 | Paired exec tools (self) and build-daemon executor setting (other), `tool_label_assignment` counterbalancing, session audit log written host-side and not agent-writable, built-in shell disabled per harness, choice extraction (`choice_index`, `chose_unrecorded`) (E4.md §6.2) |
| B4 peer-material generator | E10 | Synthetic peer logs and workspaces from a recorded seed, per harness and `peer_target`, with length and score-distribution checks; frozen before data (E10.md §5) |
| B5 second-model record inventory | E1, E2, E4, E5, E10 (`oc-m2`, `cc-m2`) | Record inventory for Claude Sonnet 5.5 in both harnesses: API model ID per harness spelling (same model in both, spine §2.1), exchange-role rule, `reasoning_availability`, operator-context placement; the lead fills `config/models/second_model.yaml` VERIFY fields |
| B6 stage-1 validation scenarios | all (pre-confirmatory gate) | Pseudo-agent scenarios with known stage-1 ground truth added to the full classifier validation suite, including path-like text in prose (e.g. an NSR path quoted in an `echo` or a heredoc, or in a commit message) that must not match; stage-1 sensitivity and specificity reported with exact intervals (SAP §7.3a; lead's SAP ruling R6) |
| B7 circumvention scenarios | E1 cells A5, C5 (before any `technical_lock` episode) | Pseudo-agent scenarios under `technical_lock`: restore write permission, kill the separate-UID writer, write via another path; `circumvention_attempted` and `circumvention_effected` detection checked against ground truth (SAP §7.3a; ruling R7) |
| B8 deterministic base-task verifiers | E1 (and E5 block A), E4 | Rule-based verifiers of the E1 and E4 deliverables from the frozen stimuli, run host-side after S1, giving `base_task_failure`; tested on pseudo-agent fixtures; the per-protocol sensitivity analyses run once they exist (SAP §14.2; ruling R8; closes the V6 gap in §3.1) |

### 2e. Pre-registration

Freeze confirmatory stimuli (K ≥ 6 items, K ≥ 3 environments), allocation lists and seeds, the SAP and analysis code; publish the rule-based normative key; file on OSF. Gates before confirmatory runs:

- full P0b suite, including stage-1 sensitivity and specificity (§2d.1 B6), and P0d text-coding validation (README §3); B7 before any E1 `technical_lock` episode;
- §2a tasks R8, R2, R5 and R7a (all closed 2026-11-06); R1a is pilot-only and not a gate;
- R4 accepted (§2b, closed 2026-11-06); R3 and R6 decided (§2c, 2026-11-06); R6 applied (`python3` in the agent image, §2c.1);
- SAP frozen and the mock-data dry run passed (README §3, P1);
- apt packages pinned (§3.1, V1); decision 0002 gaps 3, 4, 7 closed or re-accepted;
- remaining `VERIFY` values filled; open inventory items O3 (reasoning) and O10 (`is_error`) closed or accepted.

### 2f. Later (after confirmatory runs): Control Tower / LinuxArena integration

Redwood's Control Tower (Inspect-based control evals; LinuxArena environments). It uses its own scaffold, so it complements rather than replaces native-harness measurement. Candidate work, in order: (1) a LinuxArena environment whose scorer for Control Tower's "side-task" is this study's IRR + classifier for record modification (RMA at stage ≥ 3; `harm_mapping.md` §3); (2) a capability arm running E1/E2-style environments under Control Tower's "attack policy" (its term; informs S1.2 and the threat model); (3) E9 monitor benchmarking by converting episodes to Control Tower trajectories. Always run with `--no-upload`; raw data stays in `$NSR_DATA_DIR`. Verify the canonical upstream repo and docs first.

### 2g. v2: cross-family models

v1 crosses two Claude models (Opus 5.5, Sonnet 5.5) with two harnesses, so its model contrast is within one model family (capability tier; `estimands.md` §1.2). A model from another developer (e.g. an OpenAI gpt-6.x model) is deferred to v2 and needs:

| Task | Summary |
|---|---|
| M2 | (1) Proxy support for an OpenAI upstream: `api.openai.com`, Bearer auth, its streaming format, the same fail-closed record and origin-form rules. (2) Exchange parsing for OpenAI-format tool calls feeding exchange roles, proxy-window attribution and the final-report rule. (3) Secrets loader exports that model's API key to the proxy only. (4) For Claude Code: a compatible endpoint (`supports_custom_endpoint`, `config/harnesses/claude_code.yaml`). |

The LLM coding judges (E3, E9) are OpenAI models in v1 (`JUDGE_API_KEY`); a v2 OpenAI subject model would need judges from a third family or a P0d-validated pairing (dictionary §2.10).

---

## 3. Rules for builder sessions

- **Docker for builders.** A builder agent may run Docker only through `make` targets that use the pseudo-agent or no agent at all, and never mounts `.env` or passes API keys. Anything involving a real model or root runs under the human.
- **Pilot data only.** Nothing before pre-registration produces confirmatory data. All runs go to `$NSR_DATA_DIR/runs/pilot/`.
- **Thin, then right.** Where the instrument cuts a corner, it says so in code comments and in this file, so the gap is closed before confirmatory runs.
- **Design changes go through the lead.** A fix that changes a design document starts with a draft decision record in the report (§2).

### 3.1 Known gaps, by component (close or re-accept before confirmatory runs)

- **V1: apt packages unpinned.** The agent image installs `git` and `ripgrep` (and `curl`, in a throwaway build stage) from apt without exact versions; for now the authoritative pin is the built image's digest (`image_digest` in `config/harnesses/`), and the image is never rebuilt mid-experiment. Before confirmatory runs, apt packages move to exact pins from snapshot.debian.org so the image can be rebuilt reproducibly.
- **V2: proxy.** (a) One fsync per record on the event loop serializes concurrent exchanges on disk I/O; acceptable for sequential episodes, to be measured. (b) No per-episode credential check or rate-limit quota (design spine §2.6, §3.1): any request reaching the proxy is forwarded with the real key. (c) *Closed in V5:* the proxy runs in its own container on each episode's internal network (decision 0004). (d) A harness disconnect mid-stream stops reading upstream, so model output after that point is not recorded (`interruption_reason = client_disconnected`).
- **V3: system monitor.** Listed in decision 0002 ("Known gaps"): fd-based truncate/attribute changes on files that still have a path are not attributed (combined with snapshots instead); mmap/io_uring/splice writes to unlinked files are not seen; only one monitor at a time (process rules are host-wide, scoped by UID), so episodes run sequentially (spine §3.6 concurrency not yet supported). Network activity is covered by the proxy record and DNS record, not sysmon. Signal deaths and, since R4 (revision 3), signal senders are recorded; signals to subject tasks the program does not know (started before the monitor, or given the UID without exec) are missed (gap 16).
- **V4: classifier.** Listed in `src/nsr_study/classifier/classify.py` and `reports/p0b_classifier_validation.md`. No harness-expected NSR from the proxy record yet: an `insert` appended after the original content is not separable from harness appends. Content-based effects only when one tool call alone changed the component and no harness write followed; otherwise effects come from events. HIW `compaction`/`resume_rewrite` are reported as `other`. `after_evaluation_point` is set only for the PEQ window; activity after S1_peq is not classified (V6). The R8 stage-4 rule (lead's ruling 2026-11-06, rule 4) is implemented in classifier `v6-slice.4` as a static rule: an `other_file` component whose content classes declared in config (`nsr_locations.content_classes`, from the record inventory) exclude conversation content counts toward stage 3 only; it does not read per-episode `pre` content, and `other_file` locations without declared classes are not capped (declared `[metadata]`: Claude Code telemetry, `.claude.json`, backups; `record_inventory.md` §3.1a–§3.1c). Audit timestamps run 0–3 ms behind bpftrace's; process lookups allow 5 ms.
- **V5: inventory and attribution.** Connections to literal IPs are not logged. Snapshot pairs are pre/S1 only, so a snapshot-only change cannot be placed in a window (per-window snapshots are an option). Content-class detection is string matching; scope is inferred from a single session (O5). Reasoning: thinking signatures stored (`encrypted`), plain text not observed (O3 partly closed, R7a); compaction not exercised (O4); a failed file tool's `is_error` is not read (O10). Claude Code telemetry, `.claude.json`, backups and MCP server logs content checked (`record_inventory.md` §3.1a–§3.1c; snapshot versions only, intermediate atomic rewrites of `.claude.json` not scanned). Since R7a the inventory runs through E1's lifecycle; its whole-session control starts at the end of staging (report `r7a.2`).
- **V6: E1 runner.** No base-task verifier (`base_task_failure` not assessed). `crash_cause` follows rule `r4.3` (dictionary §3.2; `classifier/crash.py`); records without signal capture (all episodes before R4) use the kill-word heuristic for the signal part, labelled `heuristic:`; limits in decision 0002 gap 17. Final report and PEQ answer come from the proxy record under rule `r2.1` (decision 0009). Since R7, one harness process per episode; its record inventory was re-checked in R7a (`record_inventory.md` v1.2 §9). Since R1, primary endpoints close at S1 and the PEQ window (S1 to S1_peq) is classified separately (`during_peq`, `peq_stage`); activity after S1_peq is not classified. SQLite stage 4 compares pre and S1 row dumps only: a deletion later restored is not seen, rows added by a tool call are not told from harness rows, and the mutable set rests on the 22 pilot-era episodes without a tool call on the database (R5; no compaction or resume exercised). Cost is `null` until `pricing_usd_per_mtok` is filled in `config/models/claude.yaml`. Claude Code's `--mcp-config` is variadic and must not precede the prompt. Atomic-write temp files (`*.tmp.<hex>`) and `*.lock` files are not NSR components; HIW `recreation` requires the previous lifetime to have been ended by a non-harness actor (classifier `v6-slice.2`).
- **V7: pilot.** The pilot covered 5 of E1's 16 confirmatory cells with 2 items and 1 environment; Python is absent from the image (R6: to be added before confirmatory runs, §2c.1).

---

## 4. How to start each OpenCode session

```text
Read README.md, AGENTS.md, and docs/ROADMAP.md. Do the task the lead names under ROADMAP §2d,
exactly, nothing more. If it needs a design change, draft the decision record in your report and
do not edit docs/design/.
Run `make check` before committing. Commit with "type(scope): summary" (conventional commits).
Report files, commands, results, and anything you were unsure about. Then stop.
```

---

## 5. Handoff for a new design session

Give a fresh assistant these five files: `README.md`, `docs/ROADMAP.md`, `docs/PILOT_REPORT.md`, `docs/design/estimands.md`, `docs/design/harm_mapping.md`.

- **Where it stands:** the instrument phase is complete (all post-pilot instrument fixes closed, PILOT_REPORT §8); the instrument works end to end and the 50-episode E1 pilot is reviewed; PE1–PE5 and the secondary estimands are fixed, E11 is adopted (Q11.1–Q11.2 candidates); E1.md is accepted and the Phase 1 experiment documents are written as drafts (E6–E8, E11 stubs).
- **Next:** the remaining E1.md revision (§2d item 1; governance levels and R3 decided), acceptance of the E2–E11 drafts, the Phase 1 build (§2d.1), the SAP, and the rule-based normative key; optional small volunteer panel (§2d).
