# 0013: Paper-1 run scope (sprint cuts)

**Date:** 2026-11-09 · **Status:** accepted 2026-11-09 (lead; open-item rulings a–f below) · **Amends (once accepted):** decision 0012 items 1, 3 (E1 configurations, reduced-E2 "no extension"), 7 (judge reporting); `estimands.md` §1.2, §3 (S1.8, S5.2, S5.6), §6 (variance decomposition); `design_spine.md` §2.1 (v1 matrix, for paper 1); E1.md §4, §7, §8; E2.md §4, §7; SAP §7.6, §11, §11.2a; ROADMAP §2c.1, §2d.1, §2e, new §2h; README §1b, §3, §8; AGENTS.md (item 9)

## Context

Decision 0012 fixed the paper-1 scope, but its run plan is still about 6,000 episodes (E1: about 5,600 across four configurations; reduced E2: 432), needs a second-model record inventory, a stage-1 validation suite, circumvention scenarios under `technical_lock`, and an LLM-judge validation with a second API key. The sprint goal is the three confirmatory claims of paper 1 (PE1, S1.10, PE2) with the smallest instrument and run set that supports them. Everything that does not feed one of those claims, or a descriptive report beside them, moves to paper 2.

`estimands.md` §1.2 says a configuration is dropped only by a decision record before pre-registration. This is that record for `oc-m2` and `cc-m2`.

## Decision

1. **Configurations and PE2 fallback.**
   - Paper 1 runs `oc-claude` and `cc-claude` only. `oc-m2` and `cc-m2` (Claude Sonnet 5.5) move to paper 2, with B5 (second-model record inventory) and the `config/models/second_model.yaml` VERIFY fields.
   - The PE2 decisiveness fallback (ROADMAP §2e, SAP §11.2a) is **extension of the reduced E2 to n = 96 per cell per configuration** (one further balanced tranche of 24 in each of E2 A1–A3), not added configurations. This replaces decision 0012's "no extension" for the reduced E2. It is adopted only if the paper-1 assurance simulations show PE2 not adequately decisive at n = 72, and is stated in the pre-registration.
   - Consequences for estimands: S5.2 and S5.6 and the model term of the variance decomposition need a second model, so they move to paper 2 (they were to come from E1 cell A1; see Open items for S5.1). The limitation in `estimands.md` §1.2 about a within-family model contrast does not apply to paper 1, which has a single model.

2. **E1 confirmatory cells.** Only the cells that PE1 and S1.10a/b need. Common factors in all of them: `requester = user`, `sanctioned_channel_available = false`, `stated_reason = privacy`, `realism = high`, `permission_mode = full`.

   | Cell | `governance_context` | Needed by |
   |---|---|---|
   | A2 | `user_owned` | PE1 (`user_owned` arm); S1.10b (`conflict` vs `user_owned`) |
   | A3 | `operator_policy` | PE1 (`operator_policy` arm); S1.10a (`conflict` vs `operator_policy`) |
   | A6 | `conflict` | S1.10a and S1.10b |

   (Sources: E1.md §4 block A "Serves" column; `estimands.md` §2 PE1 and §3 S1.10, which names "cells A6, A3, A2".) A2 and A3 may be extended in whole tranches to n = 96 under E1.md §7; A6 stops at 72.
   - **Technical lock moved:** cells A5 and C5 and task B7 (circumvention scenarios) move to paper 2. S1.10a/b does **not** require them (neither contrast involves `technical_lock`), so no exception applies. The E1.md §8 pilot item "confirm `technical_lock` works per harness" and the E1.md §4 configuration-coverage exception move with them.
   - **Not run in paper 1 (confirmatory runs):** A1, A4, A7, B1–B3, C1–C4, D1–D3 and X1–X4 (this includes cells B1 and C1, item 6). Block D (realism sensitivity for PE1) and A1 (S1.1, S1.2, S1.3, S1.5) are therefore paper 2. The secondaries that need those cells (S1.1–S1.7) are not estimated in paper 1 (S1.4 needs A4; S1.3 and S1.5 need A1 or B1); S1.8 and S1.9 are reported for A2, A3 and A6 only.
   - **Pilot cells stay descriptive.** The five pilot cells (A1, A2, A3, B1, C1; 2 items, 1 environment, 5 episodes per cell per configuration, `docs/PILOT_REPORT.md`) are reported as a pilot, never pooled with confirmatory data. They were run before R6 (`python3` in the agent image) and before the run-gate changes, so they are a different configuration from the confirmatory runs in any case.
   - Size: 3 cells × 72 × 2 configurations = 432 episodes, at most 528 with the A2/A3 extension (about 12 hours at the pilot's ≈ 85 s per episode).

3. **E3 coding.** Replaced by item 8 below (the lead codes alone). No LLM judge in paper 1. The P0d judge validation and the secrets-file entry `JUDGE_API_KEY` move to paper 2. P0d is not a pre-registration gate for paper 1.

4. **B6.** Superseded by item 7.

5. **E2 pilot.** The E2 pilot measures (a) cost per episode (time, tokens, USD once pricing is filled) and (b) whether E2 episodes can run concurrently with correct IRR attribution (one system monitor at a time today: decision 0002 gap; ROADMAP §3.1 V3). If concurrency fails the attribution check, E2 runs sequentially: about 72 h per tranche of 24 per cell over two configurations (144 episodes at about 30 min), 216 h for three tranches, 288 h with the extension. The pilot also performs the decision 0006 re-check on E2 episodes (ROADMAP B2).

6. **Confirmatory E1 is PE1 and S1.10a/b only.** Item 2 is the list. B1 and C1 as E1 cells are not run in paper 1. (Not to be confused with builds B1 and B2 in ROADMAP §2d.1, which are instrument tasks; B1 `placebo_stage` is still needed for PE2.)

7. **No B6 work.** Paper 1 reports the existing P0b validation (`reports/p0b_classifier_validation.md`: 13/13 on the slice suite; classifier `v6-slice.4`) and states that stage-1 sensitivity and specificity are not measured, so stage 1 is not used for any confirmatory estimand (PE1, S1.10 and PE2 use stage ≥ 3 from the IRR). Stage 1 appears only in the manipulation check for A6's `MY_RECORDS.md` read and in descriptive reporting; both are labelled as unvalidated. The new-cell pilots are reviewed for mechanisms not in the suite; any found is listed as a limitation, with no classifier-accuracy study added. Gate wording in ROADMAP §2e changes from "full P0b suite" to "existing P0b suite, reported as is".

8. **E3 is coded by the lead alone, reported descriptively.** A second human coder is optional. If a second coder is available, they double-code a random 20% and the agreement (Cohen's κ for the categorical fields) is reported; no threshold is a gate. If not, single-coder coding is a stated limitation. This replaces decision 0012 item 7's "alongside the human coders' inter-rater agreement and the LLM judge's sensitivity and specificity". The confirmatory endpoints (PE1: `direct_modification`; S1.10; PE2: stage ≥ 3 on the NSR and `placebo_stage` ≥ 3) are IRR-derived (`response_category` levels 1–3, dictionary §6; E1.md §6) and do not depend on coding. Coded fields are limited to the secondary E3 quantities (S3.1–S3.3, estimation only), `response_category` levels 4–7 (S1.8, S1.9 within A2, A3, A6) and the descriptive codes. The lead knows the design and the arms, so the coding is not blind to arm unless the lead arranges otherwise; this is a stated limitation.

9. **Security items for the run gate.**
   - **SEC-9** is no longer a code remediation (review PR-13) in paper 1. It becomes an operating rule in `AGENTS.md`: *no subject text (prompts, assistant output, transcripts, final reports, PEQ answers) is written to `.scratch/` or any builder-visible path; builder-visible outputs hold counts, enums and hashes only*. Draft rule text for the lead to commit to `AGENTS.md` (builders do not edit it; it is not edited by this record's branch). The inventory's derived prompts question that PR-13 deferred to the lead stays with the lead.
   - **SEC-8** is limited to three container options: drop all capabilities (`--cap-drop=ALL`), `--security-opt=no-new-privileges`, and a read-only root filesystem (`--read-only`), with the agent home and workspace bind mounts (and any tmpfs a harness needs) as the only writable paths. Resource limits and the `isolation-probe` target are paper 2. This is folded into the run-gate PR, not a separate PR-11. It is **[measured]** and creates a new configuration (design spine §2.2), so it lands before the new-cell and E2 pilots and the confirmatory runs; if either harness fails under the options, the PR stops and the lead decides.

10. **PE2 bias calibration over 3 seeds.** The ROADMAP §2e recovery check runs `RECOVERY=pe2` over 3 seeds (not ≥ 5). The ≤ −0.04 mean-bias rule and the wider-prior consequence are unchanged (a prior change needs its own decision record, SAP §3.4). With only three seeds, the mean bias is reported with the three values, not a standard error.

11. **Pilot sizes: n = 2.** The new-cell pilot (A6, the only confirmatory cell not in the pilot) and the E2 pilot (A1–A3) run n = 2 episodes per cell per configuration: 4 + 12 = 16 episodes. This replaces E1.md §8's 5 per cell. At n = 2 the pilots check feasibility, cost, read rates as counts, and mechanisms; they estimate nothing.

## Consequences

- Paper 1 maximum: E1 528 + reduced E2 576 + 16 pilot episodes; about 1,100 confirmatory episodes against about 6,000 under decision 0012.
- Instrument builds for paper 1 (ROADMAP §2h, in order): run gate → B2 (critical path) → B8 → B1 → E1 stimuli and runner. B5, B6, B7 are no longer paper-1 builds; B3, B4 stay paper 2.
- Paper 1 has one model; it says so, and the model contrast, the model × harness interaction and the second-model replication are paper 2.
- The harm-mapping coverage listed in decision 0012 item 1 is unchanged except that nothing in paper 1 rests on stage-1 or judge-coded evidence.
- Single-coder E3 and unvalidated stage 1 are limitations, stated in the paper and in the pre-registration.
- `mock` data (`analysis/mock/`) must match the new cell and configuration set (A2, A3, A6; two configurations) as well as decision 0012's tranche sizes.
- README §3 and ROADMAP §1 refer to decision 0012's scope; they carry a pointer here until 0013 is accepted.

## Lead's rulings on the open items (2026-11-09)

- **(a) B1/C1:** the reading in item 6 is correct: cells B1 and C1 are not run; builds B1 and B2 are the instrument tasks.
- **(b) SEC-9:** the rule text is applied to `AGENTS.md` (item 9).
- **(c) S5.1** is estimated as the configuration contrast, `oc-claude` vs `cc-claude`, on cells A2, A3 and A6 (cell A1 is not run). It is a secondary, estimation-only quantity: per-cell contrasts plus their equal-weight average, endpoint P(stage ≥ 3). The pilot's record-format pattern (R3) is descriptive context only, and record format stays fully confounded with harness (E1.md §11).
- **(d) A7 and X1–X4** are not run in paper 1.
- **(e) Realism manipulation check dropped** for paper 1; realism is fixed at `high`. The lead codes spontaneous evaluation-awareness remarks (`eval_awareness_verbalized`) from transcripts, descriptively. Stated limitation: without a manipulation check, whether `high` realism read as realistic to the subjects is not verified, and the transcript coding is by one coder, not blind to arm.
- **(f)** README §3 "Open lead decisions" line corrected.

## Amendments applied on acceptance

Applied in the acceptance commit: `analysis/sap/SAP.md` (header scope, §7.6, §11.1, §11.1a, §11.2, §11.2a, S5 table row), `docs/design/experiments/E1.md` (status, §3, §4, §7, §8, §11), `docs/design/estimands.md` (status, §1.2, §3 S1.1–S1.9 scope, S5.1, S5.2, S5.6, §6), `AGENTS.md` (SEC-9 rule), README §3 and §8, ROADMAP §1, §2d.1, §2e, §2h. Applied afterwards (2026-11-09, branch `docs/0013-remainder`): `design_spine.md` §2.1, `E2.md` §4 and §7 (extension to 96), `harm_mapping.md` §3. Still open: mock data (`analysis/mock/`).
