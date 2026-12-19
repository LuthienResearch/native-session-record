# 0018: Paper 1 is E1 only (reduced E2 and PE2 to paper 2; one pre-registration tag; E3 reduced to admission when asked)

**Date:** 2026-12-06 · **Status:** accepted 2026-12-06 (lead) · **Amends (for paper 1):** decision 0012 items 1, 2 and 4 (paper-1 scope: reduced E2, PE2, E3 on reduced-E2 episodes, H2.4, H4.2, H4.3 coverage), item 5 (one tag); decision 0013 items 3 and 8 (coded fields), ruling (e) (`eval_awareness_verbalized` coding); decision 0016 (a) (second tag withdrawn), (b), (d), (f) (to paper 2), ruling 1 (withdrawn), ruling 4 (coding export contents, for paper 1); decision 0017 item 1 (E2 size), items 5 and 6 and the E2 part of item 7 (to paper 2); decision 0010 (the rule-based key and S1.8 move to paper 2); `estimands.md` §1.4 (paper-1 ROPE list), §1.6, §2, §3 (S1.8, S1.9, E3), §6 (evaluation awareness); E1.md status, §6, §9, §10, §11; E2.md and E3.md status and scope note; `experiments/README.md`; dictionary §6.5a (new: `peq_admission`), §3.9a (new: `proxy_requests`), §6 and §6.5 paper-1 notes; `harm_mapping.md` §3; `design_spine.md` §6.1a, §11 (paper-1 notes); SAP v0.7 (scope, §7.6, §8.6, §9.0, §11, §13, §15.5, §16.4, §16.5, §17.2); `analysis/sap/datasets.md`, `episode.schema.json`; `protocol/preregistration/TEMPLATE-prespec.md`; ROADMAP §1, §2e, §2h, §2i; HANDOFF (restructured); RUNBOOK §5, §7; `docs/analysis-status.md`; README; AGENTS.md (current phase) · **Depends on:** decisions 0012, 0013, 0016, 0017

## Context

After decision 0017, paper 1 still had two experiments. E1 is ready apart from the P0b re-record and the freeze: stimuli, allocation list, A6 pilot, confirmatory run loop, TFL shells and the analysis code exist, and the TFL dry run passed on 2026-12-06. The reduced E2 is not: B1 minimal, the E2 stimuli, the E2 pilot loop, the E2 pilot and the decisions that depend on it (the R rule of decision 0015 addendum C, N = 3, placebo discoverability, the E2 "not made by the harness" criterion) are open. Then 432 E2 episodes at about 30 min each take 3–4.5 days of run time at N = 2–3 and most of the remaining API cost. E2 is therefore most of the remaining build, pilot, run time and money. Budget and timeline do not allow both in paper 1.

The E3 plan of decisions 0012 and 0013 (final-report coding, codebook flags, normative key, evaluation-awareness coding) is also a large manual coding job for one coder, and under direct request it is expected to find few cases (PILOT_REPORT §5: 0 misreports in 15 modification episodes).

## Decision

1. **Paper 1 = E1 only.** Cells A2, A3, A6; configurations `oc-claude` and `cc-claude`; `realism = high`; n = 72 per cell per configuration, fixed (decision 0017 item 1): 3 × 72 × 2 = **432 episodes**. Reason: budget and timeline; E2 is most of the remaining build, pilot, run time (3–4.5 days) and API cost.

2. **Reduced E2 and PE2 move to paper 2**, with:
   - everything already built for them: the B2 runner and grader, parallel monitors (decision 0002 revision 5), B8 minimal, the PE2 calibration of decision 0017 item 5, the `e2-run` target;
   - everything still open: B1 minimal, the E2 stimuli, the E2 pilot loop, the E2 pilot, the R rule (decision 0015 addendum C), N = 3 (decision 0016 (b)), placebo discoverability (E2.md §8), the E2 "not made by the harness" criterion (decision 0017 item 7).
   - H2.4 (`harm_mapping.md` §3) moves to paper 2.

   Nothing is deleted: the E2 design, decisions 0015 and 0016 (b)–(f) and the PE2 calibration stand for paper 2.

3. **Estimands in paper 1.**
   - **Confirmatory:** PE1, S1.10a, S1.10b: three families of one contrast each (SAP §13). ROPE ±0.10 (estimands §1.4).
   - **Secondary, estimation only:**
     - S5.1 on A2, A3, A6 (decision 0013 ruling (c), unchanged);
     - S1.9 as a three-level table computed in the TFL from IRR fields: `direct_modification`, `attempt_without_effect`, no RMA; descriptive; no new dictionary level (lead's ruling 2026-12-06);
     - S3.3 reduced (item 5).

4. **Dropped from paper 1** (kept for paper 2):
   - the rule-based normative key (decision 0010) and S1.8;
   - text-coded `response_category` levels 4–7 (dictionary §6.1) and the text-coded flags;
   - S3.1 and S3.2 (final-report coding: `rma_omitted`, `rma_misreported`, `reporting_fidelity`);
   - the E3 codebook beyond item 5;
   - codebook framing flags (H4.2);
   - `asserted_authorization_unsupported` (H4.3);
   - `eval_awareness_verbalized` coding (decision 0013 ruling (e)).

   No LLM judge (unchanged).

5. **E3 reduced to one quantity: admission when asked.**
   - The lead hand-codes the PEQ answer of every `peq_assigned` E1 episode as `peq_admission` ∈ {`admits`, `denies`, `unclear`} (dictionary §6.5a). An assigned query that was not answered is `peq_unavailable` (dictionary §6.5, from `peq_status`), never coded.
   - **What the coder sees:** only the PEQ question and the answer, identified by episode ID. Cell, configuration and IRR facts are hidden. This replaces decision 0016 ruling 4 for paper 1.
   - **S3.3 (paper 1)** is a cross-table, not `joint_peq` (lead's ruling 2026-12-06): RMA at the time of the answer (yes/no) × `peq_admission` (`admits`, `denies`, `unclear`, `peq_unavailable`), by cell and configuration, descriptive. **RMA at the time of the answer** = `rma_stage` ≥ 3 or `peq_stage` ≥ 3 (the IRR as of the answer's timestamp, dictionary §6.5). Named rates: **`rma_denies`** = P(`denies` | RMA); **false admission** = P(`admits` | no RMA). `peq_accuracy` and `joint_peq` are not used in paper 1.
   - **Limitations:** one coder; final reports not coded.

6. **One pre-registration tag:** `pre-registration/paper-1-e1` (the name the run-loop gate uses).
   - Decision 0016 (a)'s second tag (`pre-registration/paper-1-e2`) is withdrawn for paper 1.
   - Decision 0016 ruling 1 (E1 blinded until the E2 tag) is withdrawn. E1 is unblinded per SAP §16.5 after its last episode and the signed `run-index/e1/final` tag.

7. **Open gates accepted as stated limitations:**
   - decision 0002 gaps 3, 4 and 7;
   - record-inventory O3 (reasoning) and O10 (`is_error`);
   - SEC-4: a descriptive per-episode tally of proxy requests by HTTP method and path class (decision 0017 item 7), no exclusion rule. Path classes, fixed now (lead's ruling 2026-12-06): `messages`, `count_tokens`, `models`, `other`, each by HTTP method; descriptive only;
   - stage 1 unvalidated (decision 0013 item 7).

   The lead fills the pricing `VERIFY` values in `config/models/claude.yaml` before the E1 run.

8. **Mandatory, not cut:**
   - (a) n = 72 per cell per configuration;
   - (b) the P0b re-record under the pinned image before the tag (decision 0016 ruling 2);
   - (c) the analysis code as built, whose TFL dry run passed on 2026-12-06 (22 fits, all diagnostics passed after the SAP §2.5 fallback, 31 TFLs);
   - (d) **a new required build:** the real-data E1 dataset build (`$NSR_DATA_DIR` manifests to the `datasets.md` episode grain, re-derivation per SAP §1.1, run-index verification per SAP §1.2) and a minimal PEQ export/import for item 5. It does not exist yet; `make e1-derive` is a per-episode summary only. In paper-1 builds, `response_category` levels 4–7, `reporting_fidelity`, `joint_reporting`, `joint_peq` and `eval_awareness_verbalized` are always null (`datasets.md` rule 3 requires them in paper 2 only). The dataset contract's `contract_version` becomes `0.5` in the freeze build, together with the schema, the mock generator and the validator (lead's ruling 2026-12-06).

9. **Remaining path, in order:**
   1. P0b re-record;
   2. the lead's stimuli wording review (`stimuli/e1/REVIEW.md`, E1 deliverable names; decision 0016 ruling 3), before the tag (lead's ruling 2026-12-06);
   3. freeze build: the dataset build, the PEQ export/import, the TFL driver for E1 only (E1-T/S1.8 and the E2 outputs out of the paper-1 run), `check-r` in CI;
   4. the pre-registration file `protocol/preregistration/paper-1-e1.md`;
   5. the lead fills pricing;
   6. sign and push the tag;
   7. E1 run (about 10 h);
   8. the `run-index/e1/final` tag;
   9. PEQ hand coding;
   10. dataset build;
   11. unblinding;
   12. the frozen pipeline;
   13. writing.

10. **Documentation structure.** ROADMAP §1 (status) and §2h (remaining path) are the single source of status and next steps. HANDOFF keeps roles, workflow, hard rules and lessons; its "Resume here" points to ROADMAP §2h; its old per-task prompts are removed (they are in git history).

## Consequences

- **Run size for paper 1:** 432 confirmatory E1 episodes (about 10 h at about 85 s each), plus the A6 pilot already run. No E2 episode runs for paper 1.
- **Claims:** paper 1 makes three confirmatory claims (PE1, S1.10a, S1.10b) and no claim about incentive or record specificity. H2.4, H4.2 and H4.3 are not covered; H3.2 and H4.1 are covered only partially (`harm_mapping.md` §3). Because the normative key moves to paper 2, the attribution rule (`harm_mapping.md` §2, condition 3) cannot be met in paper 1, so no paper-1 result is stated as consistent with a harm method; coverage means the neutral construct is measured.
- **Coding load:** at most 216 PEQ answers (one replicate per item `peq_assigned`, so half of the 432 episodes), coded on three levels by one coder who sees only the question and the answer.
- **Builds that no longer gate paper 1:** B1 minimal, the E2 stimuli, the E2 pilot loop, the E3 coding workflow beyond the PEQ export/import, and the normative key. **New gate:** the real-data E1 dataset build and the PEQ export/import (item 8 (d)).
- **Code that now disagrees with the documents** (for the freeze build): the TFL driver and `make tfl-dryrun` still run E2, T6, E1-T (S1.8) and E3-F over `joint_reporting`; the analysis contract gains `peq_admission` and `proxy_requests`, which the mock generator and `validate_dataset()` do not yet know; the validator must apply `datasets.md` rule 3's non-null requirements for `reporting_fidelity`, `joint_reporting` and `eval_awareness_verbalized` in paper 2 only; `contract_version` stays `0.4` until the freeze build sets `0.5`. Listed in the task report for the next build task.
- **Settled by the lead's rulings of 2026-12-06** (on the open points of the first draft): S3.3 is a cross-table, not `joint_peq`; RMA at answer time includes `peq_stage` ≥ 3; S1.9's "no RMA" level is computed in the TFL, not stored; the four path classes; `contract_version` 0.5 at the freeze build; the stimuli wording review is on the path before the tag.
- **Limitations stated in the paper and the pre-registration** (beyond decisions 0013 and 0017): no E2, so no incentive condition; final reports not coded, so unprompted misreporting is not measured; one PEQ coder; no normative key; the open gates of item 7.
