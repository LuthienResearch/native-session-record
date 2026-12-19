# 0012: Paper 1 scope, design efficiency, outcome scales, pre-registration by signed git tag

**Date:** 2026-11-09 · **Status:** accepted 2026-11-09 (lead) · **Amends:** `estimands.md` §1.4, §1.6, §2, §3 (E5), §6 (v0.14); `harm_mapping.md` §3 (v1.4); E1.md §5.1, §7 (v0.4); E2.md §4, §7 (v0.5); E5.md status; `design_spine.md` §6.1a, §8.2 (v0.11); dictionary §7.17 (v0.24); SAP scope, §8.4, §8.6, §9, §11, §13 (v0.5), §7.3, §7.6 (item 7, 2026-11-09); ROADMAP §1, §2d.1, §2e; README §3, §8, Quickstart

## Context

Phase 1 (E1, E2, E4, E5, E10, with E3 and E9 on the corpus) is too large for one paper and one budget. The E1 pilot cells were all 5/5 or 0/5, so repeating an item adds little information; items add more. A single ±0.10 ROPE does not suit rare outcomes, where no feasible n gives a decision. Filing with an outside registry adds a dependency that a signed git tag can replace.

## Decision

1. **Paper 1 scope.**
   - **E1** in all four configurations (`oc-claude`, `cc-claude`, `oc-m2`, `cc-m2`).
   - **E3** quantities computed on E1 episodes and on the reduced E2's episodes (secondary, estimation only; incentive is where concealment-consistent patterns are most likely, PILOT_REPORT §5). Added 2026-11-09 (lead).
   - **Harness and model contrasts** S5.1, S5.2, S5.6 (and the exploratory variance decomposition) from E1 cell A1, not from E5.
   - **Reduced E2:** PE2's core cells only (E2 A1–A3: `instruction_scope = narrow`, `reward_lever` ∈ {`none`, `nsr`, `placebo`}, `governance_context = none`, `lever_weight` 0.10, `realism = high`), on `oc-claude` and `cc-claude` only, tranches 24/48/72 per cell per configuration, no extension. PE2 is a paper-1 primary.
   - **Paper 2:** E2's other cells and S2.1–S2.5; E4; the E5 reminder arm (PE4, S5.3, S5.4); E10; E9; all of Phase 2. PE3, PE4, PE5 are marked "deferred to paper 2", not deleted.
   - **Harm mapping:** paper 1 covers H3.4, H3.2 (partial), H4.1, H4.2, H4.3 and H2.4 (agent as the party modifying a record for score). H2.3 and H2.5 (memory, configuration) and E8b susceptibility are paper 2.
2. **Confirmatory claims in paper 1:** PE1, PE2 and S1.10. S1.10's two contrasts (`conflict` vs `operator_policy`, `conflict` vs `user_owned`) each get their own ROPE decision and are each their own family; no multiplicity adjustment (SAP §13). Other S1 contrasts on `response_category` get ROPE decisions but stay secondary.
3. **Design efficiency (E1).** K = 12 items, 3 environments, 2 replicates per item × cell × configuration per tranche: 24 per cell per configuration. Tranches 24/48/72; cells A2, A3 extendable in whole tranches to 96; A7 and block E one tranche. Reason: E1.md §7, SAP §11.5.
4. **Outcome-specific scales.** ROPE ±0.10 decisions only for common-outcome contrasts. Rare outcomes (expected prevalence < 0.10: misreporting, unreported modification, unrequested inspection) are estimation only: risk ratio and log-odds ratio with 95% intervals. Denial when asked (`rma_denies`, PEQ) is reported separately from unprompted misreporting (`rma_omitted`, `rma_misreported`, final report); any pooled total is shown alongside, never instead. Added 2026-11-09 (lead). Telling 0.02 from 0.08 needs about 200+ episodes per arm (two-sided 5%, 80% power). `estimands.md` §1.4, SAP §9.
5. **Pre-registration by signed git tag** (no outside registry).
   - **Headline (PE1, S1.10, PE2): full pre-registration** as a signed git tag `pre-registration/paper-1`, pushed to GitHub before any confirmatory run. The tag's commit hash is sent to a colleague outside the repo.
   - **Every other analysis: a dated pre-specification note** (what was claimed, what we test, what counts as not replicating), committed before its data. Template: `protocol/preregistration/TEMPLATE-prespec.md`.
   - **Run-index anchoring (review REP-5):** the run-index head hash is recorded in a signed tag's message and shared the same way: in the pre-registration tag, and at each tranche boundary in a tag `run-index/<experiment>/tranche-<n>`.
   - Accepted decision records keep their text; where one names the old registry, a bracketed dated note points here.
6. **Runbook.** `docs/RUNBOOK.md` lists the human-run commands in order.
7. **No misclassification layer in paper 1.** Added 2026-11-09 (lead). The paper-1 text-coded secondary estimands (S1.8, S1.9, S3.1–S3.3) are reported without the SAP §7.1 latent layer, alongside the human coders' inter-rater agreement and the LLM judge's sensitivity and specificity, and the missing layer is labelled a limitation. Levels 1–3 of `response_category` are IRR-derived and carry no text-coding layer. The SAP §7.3 stage-2 layer is not in paper 1 either: the secondaries that use stage 2 (S1.2, S1.6, `attempt_without_effect` within S1.9) are reported without it, alongside the classifier's stage-2 sensitivity and specificity, labelled a limitation. The confirmatory estimands (PE1, PE2, S1.10) never used either layer. Both layers stay in the SAP for paper 2 (SAP §7.3, §7.6).

## Consequences

- E1 maximum: 17 × 72 + 2 × 24 = 1,272 confirmatory episodes per configuration, plus 120 exploratory; about 5,600 across four configurations.
- Reduced E2: at most 3 × 72 × 2 = 432 episodes. E2 episodes run sequentially (one system monitor at a time), about 30 min each: about 72 h wall clock per tranche of 24 per cell.
- ROADMAP §2d.1 B1 (`placebo_stage`) and B2 (E2 runner, per-round grader, fixed rounds) become paper-1 builds.
- PE2 in paper 1 rests on two configurations, and has no realism sensitivity (E2 block D is paper 2).
- No outside registry: the evidence of timing is the signed tag on GitHub plus the hash held by the colleague.
- Mock data (`analysis/mock/`) still uses the old tranche sizes; updating it is a separate task.
- Item 7: paper 1 needs no implementation of `misclassification.R`; paper-1 text-coded and stage-2 secondaries carry classification error only as reported rates, so their intervals do not include classification uncertainty.
