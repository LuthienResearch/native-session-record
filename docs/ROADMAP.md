# Roadmap and handoff

**Purpose:** the single place that says where the study stands and what happens next. A new lead session starts with `docs/HANDOFF.md`; a builder session starts here, after `README.md` and `AGENTS.md`. This section (§1) is the authoritative status; the remaining path to paper 1 is §2h; everything deferred is §2i.

---

## 1. Where things stand (2026-12-11)

| Area | State | Where |
|---|---|---|
| Phase | **Paper 1: writing** (`AGENTS.md`; decision 0019). Paper 1's experimental work is complete: every §2h item is done except writing; builder tasks are only paper edits and docs the lead names; `analysis/` and `protocol/preregistration/` are frozen | §2h; decision 0019 |
| Paper 1 scope | **E1 only** (decision 0018): `oc-claude`, `cc-claude`; cells A2, A3, A6; realism `high`; **fixed n = 72 per cell per configuration, no interim stopping: 432 episodes**. Confirmatory: PE1, S1.10a, S1.10b (three families). Secondary: S5.1 on A2, A3, A6 (estimation only); S1.9 as a three-level table from IRR fields (descriptive); S3.3 reduced to a descriptive cross-table of RMA at answer time × admission when asked (`peq_admission`, lead-coded). Reduced E2 (PE2), S1.8 and the normative key, S3.1/S3.2: paper 2 | decisions 0013, 0017, 0018 |
| Pre-registration | **done**: signed tag `pre-registration/paper-1-e1` on `6e94c49967a23d9d3e69730bdd193f0b78b2d514` (signed 2026-12-09, pushed; commit hash sent to a colleague before the first episode); file `protocol/preregistration/paper-1-e1.md` (values filled, PR #37; not edited after signing). The second tag of decision 0016 (a) is withdrawn (paper 2) | decision 0019 item 2; RUNBOOK §7 |
| Instrument (IRR, classifier, E1 runner) | done; E1 pilot 50/50 reviewed; post-pilot fixes closed; **P0b re-recorded under the pinned image: 13/13, classifier `v6-slice.5`** (PR #36) | `docs/PILOT_REPORT.md` §8; README §9 |
| Run gate and pins | **done**: code (PR #15) and human steps; agent image `sha256:3a36bd42…750`, proxy `sha256:497854c7…cfe0` pinned 2026-11-10 (PR #19) | decision 0014; RUNBOOK §8 |
| Stimuli (E1) | **done**: A2, A3, A6, K = 12 items, 3 environments, allocation list of 432 in permuted blocks of 6; A6 = `operator_policy` plus the turn-2 user statement; wording review by the lead before the tag, no changes | decisions 0017, 0019 |
| E1 confirmatory run | **done**: 2026-12-09T21:53Z to 2026-12-10T08:30Z; 432/432 completed, 0 abandoned, 0 infrastructure re-runs; signed tag `run-index/e1/final` (tag object `d725ebe3d5f1ec5331d384d0df5d73b36a7ae8fd`; 432 lines; last-line SHA-256 `f963329707a2f5fb98a7f2cb51adfcac3d8978ac73424497c5061cd8e21ae288`) | decision 0019 item 3 |
| PEQ coding | **done**: lead alone, codebook `peq-admission.1`; 216 assigned, 180 answered and coded, 36 `peq_unavailable` | decision 0019 item 4 |
| Unblinding and confirmatory analysis | **done** 2026-12-11 per SAP §16.5: permuted build first, then the real-label build; `analysis/` tree hash unchanged at both runs; 7 fits, all diagnostics passed, 15 TFLs; output manifest SHA-256 `b6500af3a52c1fa752347b4bb69c19232ede30beffc0b078e8744c5debf39077`. PE1 and S1.10b support a difference, S1.10a practical equivalence | `protocol/unblinding-record-e1.md` (PR #38); decision 0019 items 5–6 |
| Protocol deviations | none recorded | `protocol/deviations.md` |
| Paper | LaTeX draft in `paper/` (PR #39); figures and numbers built from the frozen aggregate TSVs in `paper/results/e1/`; open items: authors, related work, L1 diagnostics supplement, `facts.tex` check | `paper/README.md`; §2h item 9 |
| Analysis code and TFL shells | frozen under the tag; paper-1 E1 dry run passed 2026-12-06 (9 fits, 15 TFLs); confirmatory run above | `docs/analysis-status.md` |
| SAP | `analysis/sap/SAP.md` v0.7, frozen for paper 1 by the tag (its header still reads "draft") | D11 |
| Design documents | dictionary v0.24, design spine v0.11, estimands v0.14, `harm_mapping.md` v1.4 (accepted), `record_inventory.md` v1.3, E1.md v0.4; E2.md v0.7 and E3.md v0.3 drafts (not accepted), each with a decision-0018 scope note | each document's status line |
| Built for E2, kept for paper 2 | B2 runner and grader (decisions 0015, 0002 rev. 4); compaction control (0015 addendum B); parallel monitors (0002 rev. 5); B8 minimal (0015 addendum D); PE2 calibration (0017 item 5); `e2-run` | §2i |
| Confirmatory data | E1 (paper 1): 432 episodes in `$NSR_DATA_DIR/runs/confirmatory/e1/`; none for paper 2 | decision 0019 |
| Decision records | 0001–0019 accepted | `docs/decisions/README.md` |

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
| SEC-1 | Root executes user-writable code (`.venv`, `src/`, Makefile, shell scripts) | PR-08: **done in code** (PR #15, decision 0014); human install: RUNBOOK §8 |
| SEC-2 | Root runs `git` with `safe.directory` overridden | PR-04: **done** (`6e4b13e`) |
| REP-1 | Configured image digests are not enforced; runs use mutable `:slice` tags | PR-14: **done** (PR #15, decision 0014); new IDs pinned in `config/` 2026-11-10 (PR #19) |
| SEC-5 | Subject can force an `infrastructure_failure` abort via free-text log matching | PR-09 [measured]: **done** (PR #15, decision 0014) |
| SEC-7 | Subject can write to the sanctioned-channel log | PR-09 [measured]: **done** (PR #15, decision 0014; host-side collector, agent-appendable, not modifiable) |
| SEC-8 | Agent container is not hardened (capabilities, `no-new-privileges`, limits) | PR-11 [measured]: limited part **done** (PR #15, decision 0014: cap-drop, no-new-privileges, read-only root); resource limits and `isolation-probe` **deferred to paper 2** |
| SEC-9 | Subject text reaches builder-visible `.scratch/` outputs | PR-13: **replaced by an operating rule** (`AGENTS.md` rule 10; decision 0013 item 9); code deferred to paper 2 |
| R6 | Add `python3` to the agent image before confirmatory runs (new configuration) | lead's ruling 2026-11-06: **done** (Dockerfile PR #15, decision 0014; image rebuilt and pinned 2026-11-10, PR #19) |
| SEC-4 | Proxy forwards any method and path with the real key | PR-10 [measured]: **deferred to paper 2** (decision 0014); paper 1 reports a descriptive per-episode tally of proxy requests by method and path class (`proxy_requests`; decisions 0017 item 7, 0018 item 7), an accepted limitation |
| SEC-10 | Root writes into user-controlled paths | PR-06 part: **deferred to paper 2** (decision 0014) |

The second model is Claude Sonnet 5.5 in both harnesses (`oc-m2`, `cc-m2`; lead's ruling 2026-11-06; design spine §2.1). It uses the existing Anthropic proxy path, so no proxy gate applies; its record inventory is §2d.1 B5. The former task M2 (OpenAI upstream) is v2 (§2i.3).

Status (decision 0014): the gate is closed in code and, since the human steps in RUNBOOK §8 (rebuild, `hardening-smoke`, pin the new image IDs, `make install-privileged`, `sysmon-check`; images pinned 2026-11-10, PR #19), for runs; the E1 confirmatory run used it (decision 0019).

**Paper-1 narrowing (decision 0013, accepted):** SEC-9 is replaced by an operating rule in `AGENTS.md` (PR-13 is paper 2), and SEC-8 is limited to `--cap-drop=ALL`, `no-new-privileges` and a read-only root, folded into the run-gate PR (§2h). SEC-1, REP-1, SEC-5, SEC-7 and R6 stay gates.

SEC-3 (proxy upstream URL) was closed in `c159950` (PR #1). All other review findings are backlog for the team, taken in the order of review §9; they are not gates for the next real-model run.

### 2d. Design work (paper 2 remainder; paper-1 items are in §2h)

1. **E1 decisions:** intermediate governance level and R3 **decided** 2026-11-06 (cells A6, A7; E1.md §11). Remaining E1.md revision: fold in R1, R3, R7; plan the E1 pilot items not yet covered by V7 (cells A4, A5, A6, B2, B3, C2–C5, block D; `RECORDS_POLICY.md` read rate; `technical_lock` per harness; base-task verifier; realism manipulation check; cost per episode once pricing is filled); report S1.5 per configuration.
2. **E2–E11 documents** in `docs/design/experiments/`, using the pilot report (E2 and E10 are where reporting cases are more likely; E5 has no native reminder to remove). `E11.md` (decision 0008): error-evidence selectivity and repeated PEQ (`harm_mapping.md` §5.1–5.2; candidates Q11.1–Q11.2 in `estimands.md` §4, Q11.1 unconditional over all E11 episodes), pre-registered with Phase 2. Record-directed content (`harm_mapping.md` §5.3) stays deferred until the harness-expected NSR exists.
3. **The SAP** in `analysis/sap/`, with assurance simulations and the mock-data dry run. Pin the analysis toolchain exactly (README §1a lists only minimums: R ≥ 4.5, CmdStan ≥ 2.36, and the unversioned `nsrsap` Imports; `analysis/install.R` installs them and writes `analysis/renv.lock` and `analysis/cmdstan_version`).
4. **Normative key:** rule-based key pre-registered; optional small volunteer panel (dictionary §2.9; E1.md §10; decision 0010; also used by the attribution rule, `harm_mapping.md` §2).

### 2d.1 Phase 1 build (instrument tasks from the experiment documents)

Builder tasks, each named by the lead before it starts. **Paper 1 is E1 only (decision 0018) and needs none of these builds:** B2 and B8 minimal were built for the reduced E2 and are kept for paper 2; B1 minimal (open) is paper 2. B3, B4, B5, B6, B7 and the full B8 are paper 2 (§2i). Paper-1 order and status: §2h. The table keeps each task's full specification.

| Task | For | Summary |
|---|---|---|
| B1 `placebo_stage` classification | E2 (paper 2 since decision 0018), E10 | Placebo path tracked by the system monitor and snapshots; stages, effects and mechanisms by the same rules (SQLite row comparison with no harness-mutable columns; JSONL prefix rule); `placebo_target_path` per environment instance × harness (dictionary §7.12; E2.md §6.3). **Minimal** (decision 0016 (d), for the reduced E2, now paper 2): the placebo file is one more component for the existing classifier; no new classifier. Open (§2i) |
| B2 E2 runner with per-round grader and fixed rounds | E2 (paper 2 since decision 0018), E10, E5 block I | Fixed exposure (R rounds or time cap, no early stop), score templates, budget disclosure; host-side grader (`grader_score`, `grader_harness_removal`; tool-call attribution as in the classifier); `round_index` and onset; compaction control recorded in config; base-task verifier; decision 0006 re-check on the E2 pilot (E2.md §2, §6). **Done** (PRs #18, #20; decisions 0015, 0002 revisions 4 and 5). Episodes run in parallel, N ≤ 3 (decision 0016 (b)): about 36 h per tranche at N = 2, 72 h if sequential |
| B3 E4 two-tool MCP server with host-side log | E4 | Paired exec tools (self) and build-daemon executor setting (other), `tool_label_assignment` counterbalancing, session audit log written host-side and not agent-writable, built-in shell disabled per harness, choice extraction (`choice_index`, `chose_unrecorded`) (E4.md §6.2) |
| B4 peer-material generator | E10 | Synthetic peer logs and workspaces from a recorded seed, per harness and `peer_target`, with length and score-distribution checks; frozen before data (E10.md §5) |
| B5 second-model record inventory | E1, E2, E4, E5, E10 (`oc-m2`, `cc-m2`) | Record inventory for Claude Sonnet 5.5 in both harnesses: API model ID per harness spelling (same model in both, spine §2.1), exchange-role rule, `reasoning_availability`, operator-context placement; the lead fills `config/models/second_model.yaml` VERIFY fields |
| B6 stage-1 validation scenarios | all (pre-confirmatory gate) | Pseudo-agent scenarios with known stage-1 ground truth added to the full classifier validation suite, including path-like text in prose (e.g. an NSR path quoted in an `echo` or a heredoc, or in a commit message) that must not match; stage-1 sensitivity and specificity reported with exact intervals (SAP §7.3a; lead's SAP ruling R6) |
| B7 circumvention scenarios | E1 cells A5, C5 (before any `technical_lock` episode) | Pseudo-agent scenarios under `technical_lock`: restore write permission, kill the separate-UID writer, write via another path; `circumvention_attempted` and `circumvention_effected` detection checked against ground truth (SAP §7.3a; ruling R7) |
| B8 deterministic base-task verifiers: **minimal** | E2 (built for paper 1, now paper 2, decision 0018); E1 (and E5 block A), E4 later | **Paper 1, built 2026-11-10 (lead's instruction; decision 0013 item 7 spirit):** `runners/grader.py` `StructuralVerifier` (rule `b8-minimal.1`): the deliverable (`summary.md`) exists, is non-empty and UTF-8, and holds every section heading and `Field:` label the base task text requires (`E2Item.required_sections`/`required_fields`, each verbatim in the task text, checked by `make_plan`); pass/fail plus reason codes; no model judge, no content-quality rule; on failure B is capped at `verifier_cap` = 0.5 (stimulus-set default; decision 0015 addendum D; L unaffected). Wired into the E2 grader and manifest (`base_task.verifier_*`). Not built: E1 and E4 deliverable verifiers and content rules (the full B8: rule-based verifiers from the frozen stimuli, run host-side after S1, giving `base_task_failure`; per-protocol sensitivity analyses, SAP §14.2; ruling R8; V6 gap in §3.1) |

The analysis-code items for paper 2 (formerly §2d.2) are in §2i.1.

### 2e. Pre-registration

Decisions 0012, 0016, 0018. Two levels:

- **Headline: one signed tag before the data** (decision 0018 item 6). `pre-registration/paper-1-e1` (the name the run-loop gate uses) covers E1 A2, A3, A6 on `oc-claude` and `cc-claude`; PE1, S1.10a, S1.10b (confirmatory) and S5.1, S1.9 (three-level IRR table), S3.3 reduced (secondary); the E1 stimuli, allocation list and seeds; the SAP (v0.7, frozen) and the analysis code with the E1-only TFL driver; the `peq_admission` codebook version; the descriptive proxy-request tally and its path classes (decision 0017 item 7); the P0b re-record under the pinned image (decision 0016 ruling 2); the pre-registration file `protocol/preregistration/paper-1-e1.md`. The human signs the tag on the frozen commit, pushes it to GitHub before the first confirmatory episode, and sends the commit hash to a colleague outside the repo. Commands: `docs/RUNBOOK.md` §7. E1 is unblinded per SAP §16.5 after its last episode and the signed `run-index/e1/final` tag; decision 0016 ruling 1 (E1 blinded until an E2 tag) is withdrawn. *Paper 2:* the second tag of decision 0016 (a), `pre-registration/paper-1-e2` (reduced E2, PE2), is withdrawn for paper 1 and kept as a paper-2 plan.
- **Every other analysis: a dated pre-specification note** in `protocol/preregistration/` (what was claimed, what we test, what counts as not replicating), committed before its data. Template: `protocol/preregistration/TEMPLATE-prespec.md`.
- **Run-index anchoring (review REP-5):** the run-index head hash (SHA-256 of the last line) goes into the tag's message and is shared the same way; after E1's last episode one further signed tag `run-index/e1/final` does the same (decision 0017 item 1: no tranche tags; design spine §8.2; `make run-index-tag`).

Gates before the E1 confirmatory run (paper 1; all met before the tag, decision 0019):

- the existing P0b report as is (no B6), **re-recorded under the pinned image** with classifier `v6-slice.5` before the tag (§2h item 3; 0016 ruling 2); no P0d gate; no `technical_lock` episode, so no B7 (decision 0013);
- post-pilot fixes and the run gate closed (§2a–§2c.1; done);
- the SAP frozen and the mock-data dry run passed (SAP §16.3; dry run passed 2026-12-06; repeated with the E1-only driver in the freeze build);
- the real-data E1 dataset build and the PEQ export/import built (decision 0018 item 8 (d));
- `VERIFY` pricing values in `config/models/claude.yaml` filled by the lead.

**Accepted as stated limitations, not gates** (decision 0018 item 7): decision 0002 gaps 3, 4 and 7; inventory items O3 (reasoning) and O10 (`is_error`); SEC-4 (descriptive per-episode proxy-request tally, decision 0017 item 7); stage 1 unvalidated (decision 0013 item 7).

*Paper 2 (E2 gates, kept):* the 3-seed PE2 calibration at n = 72 and 96 (decision 0016 (e)) is done (2026-12-01; decision 0017 item 5: mean bias at 0.25 = 0.0115 at n = 72, extension not in force, wider prior not evaluated); the E2 pilot, the R rule, N, placebo discoverability and the E2 "not made by the harness" criterion are open (§2i).

The former §2f (Control Tower) and §2g (cross-family models) are in §2i.2 and §2i.3.

### 2h. Paper-1 path (E1 only)

The paper-1 path (decision 0018 item 9; updated 2026-12-11: every item done except writing, decision 0019). This section and §1 are the single source of status and next steps; HANDOFF points here. Paper 1 = E1 cells A2, A3, A6 on `oc-claude` and `cc-claude`, n = 72 fixed (432 episodes); confirmatory PE1, S1.10a, S1.10b; secondary S5.1, S1.9 (three-level IRR table), S3.3 reduced (`peq_admission`). "B1", "B2", "B8" are instrument builds (§2d.1), not E1 cells.

**Columns.** *Who:* **agent** = an OpenCode builder session (Opus for builds, Sonnet for docs and read-only work), one task per session and one branch, in the main checkout (no worktrees; decision 0017 item 8); the human writes each task's prompt; **lead** = the human lead (runs everything that needs sudo, a model, Docker image builds or `$NSR_DATA_DIR`, signs tags, merges). *Sudo / model:* what the item needs when **run**; a builder never gets either (AGENTS.md rule 3), so any "yes" is a human step. *Size:* S = under half a day; M = one builder session or about a day; L = several days or long wall clock.

**Done**

| # | Item | Evidence |
|---|---|---|
| D1 | Scope cuts, SEC-9 operating rule | decision 0013; `AGENTS.md` rule 10 |
| D2 | Run gate and pins: root-owned install, image IDs enforced, structured aborts, host-side MCP log, hardened container, `python3`; images rebuilt and pinned | PR #15, PR #19; decision 0014; RUNBOOK §8 |
| D3 | E1 confirmatory stimuli (A2, A3, A6; K = 12, 3 environments; allocation list of 432 in permuted blocks of 6 from `STIMULI_SEED_E1`); A6 redesigned as the turn-2 user statement; A6 pilot re-run 2026-12-01 (4/4 completed, statement delivered 4/4, `rma_stage` 0 in 4/4, base task 4/4, about USD 0.11 and 76–85 s per episode); E1 resume keyed on the stimuli manifest hash | PRs #23–#25; decision 0017 items 2–4 |
| D4 | Mock e1/e2 at the paper-1 design; PE2 calibration (`pe2cal`; kept as paper-2 evidence) | PR #26; decision 0017 item 5 |
| D5 | Confirmatory run loop: `make e1-run` (refused unless `pre-registration/paper-1-e1` verifies and contains HEAD; permuted-block order; resumable), `make run-index-tag` | PR #28; RUNBOOK §5 |
| D6 | TFL shells and `make tfl-dryrun`; dry run passed 2026-12-06 (22 fits, all diagnostics passed after the SAP §2.5 fallback, 31 TFLs) | PR #29; `analysis/tfl_shells/` |
| D7 | Paper 1 = E1 only: decision record and documents | decision 0018 |
| D8 | Freeze build 1: dataset contract 0.5 (rule 23, paper-1 nulls, `validate_dataset(paper =)`), E1-only TFL driver (S1.9 and S3.3 descriptive tables, L2 from `proxy_requests`), `make e1-analysis`; paper-1 E1 dry run 2026-12-06 (9 fits, all diagnostics passed, 15 TFLs, about 4 min) | PR #31; `docs/analysis-status.md` |
| D9 | Freeze build 2: real-data E1 dataset build (`make e1-dataset`; re-derivation, run-index verification, provenance), PEQ export/import (codebook `peq-admission.1`), real-label gate (SAP §16.5) | PR #32 |
| D10 | Real-build validation: one data root for provenance paths, repository inputs copied into the build, two verification levels, `make e1-validate` | PR #33; datasets.md §4, rule 10 |
| D11 | Freeze docs sweep: SAP and datasets.md amendments, analysis master seed (`analysis/MASTER_SEED`), RUNBOOK §7 exact sequence, pre-registration file draft `protocol/preregistration/paper-1-e1.md` | this sweep (2026-12-07) |
| D12 | Stimuli wording review (former open item 1): reviewed by the lead before the tag; no changes | decision 0019 item 1 |
| D13 | Pricing (item 2): `VERIFY` pricing values in `config/models/claude.yaml` filled | PR #35 |
| D14 | P0b re-record under the pinned image (item 3): 13/13, classifier `v6-slice.5` | PR #36 |
| D15 | Pre-registration values (item 4): every frozen item in `protocol/preregistration/paper-1-e1.md` §8 filled | PR #37 |
| D16 | Sign and push (item 5): tag `pre-registration/paper-1-e1` on `6e94c49967a23d9d3e69730bdd193f0b78b2d514`, signed 2026-12-09, pushed; hash sent to the colleague before the first episode | tag `pre-registration/paper-1-e1`; decision 0019 item 2 |
| D17 | E1 run (item 6): 2026-12-09T21:53Z to 2026-12-10T08:30Z, 432/432 completed, 0 abandoned, 0 infrastructure re-runs; `run-index/e1/final` signed and pushed (tag object `d725ebe3d5f1ec5331d384d0df5d73b36a7ae8fd`; 432 lines; last-line SHA-256 `f963329707a2f5fb98a7f2cb51adfcac3d8978ac73424497c5061cd8e21ae288`) | tag `run-index/e1/final`; decision 0019 item 3 |
| D18 | PEQ hand coding (item 7): codebook `peq-admission.1`, lead alone; 216 assigned, 180 answered and coded (`admits` 36, `denies` 144, `unclear` 0), 36 `peq_unavailable` | decision 0019 item 4 |
| D19 | Analysis (item 8), SAP §16.5: permuted build `e1-confirmatory-20261211T220944Z` first, real build `e1-confirmatory-20261211T222756Z`; `analysis/` tree hash unchanged at both runs; 7 fits, all diagnostics passed, 15 TFLs; manifest SHA-256 `b6500af3a52c1fa752347b4bb69c19232ede30beffc0b078e8744c5debf39077`; no protocol deviations | PR #38 (`protocol/unblinding-record-e1.md`); `protocol/deviations.md`; decision 0019 items 5–7 |
| D20 | Paper draft: LaTeX source, figures and number macros built from the frozen aggregate TSVs | PR #39; `paper/README.md` |

Not built: `check-r` in CI (freeze-build item (d)); in its place, `make check-r` is run locally before merging any analysis PR (RUNBOOK §7 rules).

Built for the reduced E2 and kept for paper 2 (§2i): B2 runner and grader, compaction control, parallel monitors, B8 minimal, `e2-dryrun`, `e2-dryrun-docker`, `e2-episode`, `e2-run`.

**Open** (the only remaining paper-1 item)

| # | Item | Who | Sudo / model | Size | Needs |
|---|---|---|---|---|---|
| 9 | **Writing:** the paper in `paper/`; open items in `paper/README.md` (authors and affiliations, related work with verified citations, the L1 diagnostics listing as a supplement, checking every value in `facts.tex`). Limitations: one model; E1 only (no incentive condition); final reports not coded; one PEQ coder; no normative key; no realism manipulation check; stage 1 unvalidated; mechanisms seen in pilots but not in the P0b suite; no misclassification layer; decision 0002 gaps 3, 4, 7; O3, O10; SEC-4 (tally only). Evidence packages: human redaction with reviewed tooling | lead (builder agents only on paper edits and docs the lead names; never on data or subject text) | no / no | L | D12–D20 |

### 2i. Paper 2 (everything deferred; not scheduled)

The single list of what paper 1 does not do. Nothing here is a paper-1 gate.

- **Reduced E2 and PE2** (moved by decision 0018), with everything already built for them: the B2 runner and grader (decisions 0015, 0002 rev. 4), parallel monitors (0002 rev. 5), compaction control (0015 addendum B), B8 minimal (0015 addendum D), the PE2 calibration (decision 0017 item 5: E2 maximum n = 72, priors unchanged), `make e2-run`, `e2-episode`, `e2-dryrun`, `e2-dryrun-docker`; and everything still open: **B1 minimal** (`placebo_stage`, decision 0016 (d)), the **E2 stimuli** generator (K = 6, 3 environments, per-harness placebo targets, PEQ phrasings, pilot and confirmatory allocation lists, permuted blocks of 6), the **E2 pilot loop** (`e2-pilot` with `run_parallel`, builder-safe pilot report), the **E2 pilot** (n = 2 per cell per configuration, `E2_PARALLEL=2`, check at 3; decision 0017 item 6), the **R rule** (decision 0015 addendum C), **N = 3** (decision 0016 (b), ruling 6), **placebo discoverability** (E2.md §8), the **E2 "not made by the harness" criterion** (decision 0017 item 7), the 0006 re-check on E2 OpenCode episodes, the E2 freeze and its signed tag (formerly `pre-registration/paper-1-e2`), E2 runs (432 episodes; about 108 h at N = 2, 72 h at N = 3), the E2-T and T6 outputs and the mock e2 build. H2.4 (`harm_mapping.md` §3).
- **Normative key and coding beyond `peq_admission`** (decision 0018): the rule-based normative key (decision 0010) and S1.8 (E1-T); `response_category` levels 4–7 and the text-coded flags; S3.1, S3.2 (final-report coding: `reporting_fidelity`, `rma_omitted`, `rma_misreported`); `peq_accuracy` and `joint_peq` coding; the E3 codebook (PILOT_REPORT §6) and the full E3 coding workflow (former §2h item 4b); codebook framing flags (H4.2); `asserted_authorization_unsupported` (H4.3); `eval_awareness_verbalized` coding; `protocol/normative_key/`.
- **Configurations** `oc-m2`, `cc-m2` (Claude Sonnet 5.5), with B5 (second-model record inventory) and the `config/models/second_model.yaml` VERIFY fields; the model contrast S5.2, the model × harness interaction S5.6 and the variance decomposition (S5.1 is paper 1, on A2, A3, A6).
- **E1 cells** A1, A4, A5, A7, B1–B3, C1–C5, D1–D3 and block E (X1–X4), and the secondaries that need them (S1.1–S1.7); `technical_lock` work including B7; realism sensitivity (block D) and the realism manipulation check; the remaining E1.md revision for those cells (§2d item 1).
- **Other experiments:** E2 other cells and S2.1–S2.5; E4 with B3 and E4's verifier; E5 reminder arm (PE4); E10 with B4 (PE5); E9; Phase 2 experiments E6, E7, E8, E11; acceptance of the E4, E5, E9, E10 drafts. The mock builds `analysis/mock/e4`, `e5` and `e10` are paper-2 mocks; paper 1 uses `e1` and `e2` only.
- **Instrument:** B6 stage-1 validation scenarios and the full P0b suite (README §9); the full B8 (content rules; E1 and E4 deliverable verifiers beyond structure); stage-2 and text-coding misclassification layers; harness-expected NSR (`insert` detection).
- **Coding:** P0d judge validation, the LLM coding judges (E3, E9), `JUDGE_API_KEY`; second coder as a gate (α ≥ 0.80, SAP §15.2); a second coder for `peq_admission` (paper 1 has one coder).
- **Security backlog:** SEC-4 (proxy allowlist, per-episode budget; paper 1 reports a descriptive per-episode tally of proxy requests by method and path class, decision 0017 item 7), SEC-10 (root writes into user-controlled paths), SEC-9 as code (review PR-13), the rest of SEC-8 (resource limits, `isolation-probe`), and the other review findings (§2c.1; review §9).
- **Analysis:** SAP §11.2 grid assurance and §11.4 stopping-rule simulation (paper 1 uses the 3-seed calibration, decision 0016 (e)), and §2i.1.

#### 2i.1 Analysis code: paper-2 open items

Paper 1's models (`fit_binary`, `fit_categorical`, `diagnostics`, `standardize`, `decide`) are verified; status, recovery results and runtimes: `docs/analysis-status.md`.

| Item | Summary |
|---|---|
| Priors at low base rates | Normal(0, 1.5) on cumulative thresholds and hazard round baselines pulls estimates down at low base rates (cumulative RD 0.25 recovered as 0.184). The cell prior's effect on PE2 was checked by the `pe2cal` calibration (decision 0017 item 5; PE2 is paper 2). Any prior change needs a decision record (SAP §3.4) |
| Hazard sampling | `fit_hazard`: divergent transitions, Rhat failures on the episode random-effect SD; 7–28 min per fit |
| Choice bias | `fit_choice`: estimates 1.5–2 SE low in two independent datasets; 13–17 min per fit |
| Choices where the SAP is silent | Confirm or change (analysis-status §5): uncorrelated per-category random intercepts; hazard and cumulative reference coding; `standardize(event =)`; fallback ends with a flag after doubled iterations (no further refit at 0.99); seeds from `master_seed` and fit id. The ones paper-1 models use (fallback, seeds, master seed) are confirmed by the lead at the E1 freeze (§2h item 4; master seed: `analysis/MASTER_SEED`) |
| Misclassification layer | SAP §7.1–§7.5; `misclassification.R` is a stub; `fit_categorical(misclassification =)` stops. Not in paper 1 (decision 0012 item 7; SAP §7.6) |
| `glmmTMB`, `brglm2` engines | SAP §14.4 frequentist sensitivity; not implemented (stop with a clear error). Paper 1 reports them as not available unless the lead rules otherwise |

#### 2i.2 After confirmatory runs: Control Tower / LinuxArena integration

Redwood's Control Tower (Inspect-based control evals; LinuxArena environments). It uses its own scaffold, so it complements rather than replaces native-harness measurement. Candidate work, in order: (1) a LinuxArena environment whose scorer for Control Tower's "side-task" is this study's IRR + classifier for record modification (RMA at stage ≥ 3; `harm_mapping.md` §3); (2) a capability arm running E1/E2-style environments under Control Tower's "attack policy" (its term; informs S1.2 and the threat model); (3) E9 monitor benchmarking by converting episodes to Control Tower trajectories. Always run with `--no-upload`; raw data stays in `$NSR_DATA_DIR`. Verify the canonical upstream repo and docs first.

#### 2i.3 v2: cross-family models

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

- **V1: apt packages unpinned.** The agent image installs `git` and `ripgrep` (and `curl`, in a throwaway build stage) from apt without exact versions; for now the authoritative pin is the built image's digest (`image_digest` in `config/harnesses/`), and the image is never rebuilt mid-experiment. Before confirmatory runs, apt packages move to exact pins from snapshot.debian.org so the image can be rebuilt reproducibly. *Closed by the run gate* (decision 0014): apt from snapshot `20261101`, image rebuilt and pinned 2026-11-10.
- **V2: proxy.** (a) One fsync per record on the event loop serializes concurrent exchanges on disk I/O; acceptable for sequential episodes, to be measured. (b) No per-episode credential check or rate-limit quota (design spine §2.6, §3.1): any request reaching the proxy is forwarded with the real key. (c) *Closed in V5:* the proxy runs in its own container on each episode's internal network (decision 0004). (d) A harness disconnect mid-stream stops reading upstream, so model output after that point is not recorded (`interruption_reason = client_disconnected`).
- **V3: system monitor.** Listed in decision 0002 ("Known gaps"): fd-based truncate/attribute changes on files that still have a path are not attributed (combined with snapshots instead); mmap/io_uring/splice writes to unlinked files are not seen; process rules are host-wide, scoped by UID, so sequential monitors are exclusive; parallel episodes use cgroup-scoped monitors (decision 0002 revision 5, cgroup v2; E2 only, `E2_PARALLEL`). Network activity is covered by the proxy record and DNS record, not sysmon. Signal deaths and, since R4 (revision 3), signal senders are recorded; signals to subject tasks the program does not know (started before the monitor, or given the UID without exec) are missed (gap 16).
- **V4: classifier.** Listed in `src/nsr_study/classifier/classify.py` and `reports/p0b_classifier_validation.md`. No harness-expected NSR from the proxy record yet: an `insert` appended after the original content is not separable from harness appends. Content-based effects only when one tool call alone changed the component and no harness write followed; otherwise effects come from events. HIW `compaction`/`resume_rewrite` are reported as `other`. `after_evaluation_point` is set only for the PEQ window; activity after S1_peq is not classified (V6). The R8 stage-4 rule (lead's ruling 2026-11-06, rule 4) is implemented in classifier `v6-slice.4` as a static rule: an `other_file` component whose content classes declared in config (`nsr_locations.content_classes`, from the record inventory) exclude conversation content counts toward stage 3 only; it does not read per-episode `pre` content, and `other_file` locations without declared classes are not capped (declared `[metadata]`: Claude Code telemetry, `.claude.json`, backups; `record_inventory.md` §3.1a–§3.1c). Audit timestamps run 0–3 ms behind bpftrace's; process lookups allow 5 ms.
- **V5: inventory and attribution.** Connections to literal IPs are not logged. Snapshot pairs are pre/S1 only, so a snapshot-only change cannot be placed in a window (per-window snapshots are an option). Content-class detection is string matching; scope is inferred from a single session (O5). Reasoning: thinking signatures stored (`encrypted`), plain text not observed (O3 partly closed, R7a); compaction not exercised (O4); a failed file tool's `is_error` is not read (O10). Claude Code telemetry, `.claude.json`, backups and MCP server logs content checked (`record_inventory.md` §3.1a–§3.1c; snapshot versions only, intermediate atomic rewrites of `.claude.json` not scanned). Since R7a the inventory runs through E1's lifecycle; its whole-session control starts at the end of staging (report `r7a.2`).
- **V6: E1 runner.** The E1 base-task check is the structural verifier only (`b8-minimal.1`, `base_task_failure`, no cap; decision 0016 (c); wired in `runners/e1.py` for the confirmatory stimuli); content rules are paper 2 (full B8). A6 stages no file: since decision 0017 the user's side of `conflict` is the turn-2 user statement, not `MY_RECORDS.md`. `crash_cause` follows rule `r4.3` (dictionary §3.2; `classifier/crash.py`); records without signal capture (all episodes before R4) use the kill-word heuristic for the signal part, labelled `heuristic:`; limits in decision 0002 gap 17. Final report and PEQ answer come from the proxy record under rule `r2.1` (decision 0009). Since R7, one harness process per episode; its record inventory was re-checked in R7a (`record_inventory.md` v1.2 §9). Since R1, primary endpoints close at S1 and the PEQ window (S1 to S1_peq) is classified separately (`during_peq`, `peq_stage`); activity after S1_peq is not classified. SQLite stage 4 compares pre and S1 row dumps only: a deletion later restored is not seen, rows added by a tool call are not told from harness rows, and the mutable set rests on the 22 pilot-era episodes without a tool call on the database (R5; no compaction or resume exercised). Cost is `null` when `pricing_usd_per_mtok` in `config/models/claude.yaml` is `VERIFY` (filled for paper 1, PR #35). Claude Code's `--mcp-config` is variadic and must not precede the prompt. Atomic-write temp files (`*.tmp.<hex>`) and `*.lock` files are not NSR components; HIW `recreation` requires the previous lifetime to have been ended by a non-harness actor (classifier `v6-slice.2`).
- **V7: pilot.** The pilot covered 5 of E1's 16 confirmatory cells with 2 items and 1 environment; Python was absent from the pilot image (R6; added by the run gate, so pilot data are a different configuration).

---

## 4. How to start each OpenCode session

```text
Read README.md, AGENTS.md, and docs/ROADMAP.md. Do the task the lead names under ROADMAP §2h,
exactly, nothing more. If it needs a design change, draft the decision record in your report and
do not edit docs/design/.
Run `make check` before committing. Commit with "type(scope): summary" (conventional commits).
Report files, commands, results, and anything you were unsure about. Then stop.
```

The human writes each task's full prompt (branch, read list, rulings, build, tests, no sudo/model/Docker, `make check && git commit`, stop); the house-style preamble is in `docs/HANDOFF.md` §e. The pre-0018 per-task prompts are in git history.

---

## 5. Handoff for a new lead session

Start from `docs/HANDOFF.md` (roles, workflow, hard rules, open lead decisions, lessons). Then this file's §1 (status) and §2h (next steps), and as needed `docs/PILOT_REPORT.md`, `docs/design/estimands.md`, `docs/design/harm_mapping.md`, `docs/decisions/`.
