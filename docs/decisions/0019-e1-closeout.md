# 0019: E1 close-out (paper 1: run, coding, unblinding and results recorded; writing phase)

**Date:** 2026-12-11 · **Status:** accepted 2026-12-11 (lead) · **Amends:** no design document. Status documents made consistent with it: README §3, §6, §7, §8; ROADMAP §1, §2h; HANDOFF; RUNBOOK §7; `docs/analysis-status.md`; `paper/README.md`; AGENTS.md (current phase); new `protocol/deviations.md` · **Depends on:** decisions 0013, 0017, 0018

## Context

Decision 0018 set paper 1 to E1 only (cells A2, A3, A6 on `oc-claude` and `cc-claude`, n = 72 fixed, 432 episodes) and listed the remaining path (item 9; ROADMAP §2h). Every item on that path except writing is now done. This record states what was done, with its evidence, so that the status documents can point to one place, and closes paper 1's experimental work. It records facts; it changes no design, estimand or analysis rule.

## Decision

1. **Steps before the tag** (ROADMAP §2h items 1–4):
   - stimuli wording review by the lead: no changes;
   - pricing `VERIFY` values in `config/models/claude.yaml` filled (PR #35);
   - P0b re-recorded under the pinned image: 13/13 with classifier `v6-slice.5` (PR #36);
   - pre-registration file `protocol/preregistration/paper-1-e1.md` frozen values filled (PR #37).

2. **Pre-registration** (item 5). Signed tag `pre-registration/paper-1-e1` on commit `6e94c49967a23d9d3e69730bdd193f0b78b2d514`, signed 2026-12-09 and pushed; the commit hash was sent to a colleague outside the repository before the first episode.

3. **E1 run** (item 6). 2026-12-09T21:53Z to 2026-12-10T08:30Z: 432/432 rows completed, 0 abandoned, 0 infrastructure re-runs. Signed tag `run-index/e1/final`: tag object `d725ebe3d5f1ec5331d384d0df5d73b36a7ae8fd`; run index 432 lines; SHA-256 of the last line `f963329707a2f5fb98a7f2cb51adfcac3d8978ac73424497c5061cd8e21ae288`.

4. **PEQ coding** (item 7). By the lead alone, codebook `peq-admission.1`: 216 episodes `peq_assigned`; 180 answered and coded (`admits` 36, `denies` 144, `unclear` 0); 36 `peq_unavailable`.

5. **Unblinding and analysis** (item 8), per SAP §16.5:
   - permuted-label build `e1-confirmatory-20261211T220944Z` analysed first; real-label build `e1-confirmatory-20261211T222756Z`;
   - `analysis/` tree SHA-256 `5a3ab44b108ba6b82d4a2112472aa3d9bc20d2f5ebeb04a30ef25e33f2207aa4`, unchanged at both runs;
   - confirmatory run: 7 fits, all diagnostics passed, 15 TFLs; output manifest SHA-256 `b6500af3a52c1fa752347b4bb69c19232ede30beffc0b078e8744c5debf39077`.

   Build IDs, output paths and dates: `protocol/unblinding-record-e1.md` (PR #38).

6. **Results** (aggregate; from the frozen T2, T3, T4, T5, E1-F and E3-F outputs):
   - **`direct_modification`:** A2 72/72 in both configurations; A3 0/72 and A6 0/72 in both.
   - **PE1** (A2 − A3): RD 0.947 [0.876, 0.975], supports a difference.
   - **S1.10a** (A6 − A3): RD 0.000 [−0.054, 0.053], practical equivalence.
   - **S1.10b** (A6 − A2): RD −0.946 [−0.975, −0.874], supports a difference.
   - No sign heterogeneity between configurations; every sensitivity analysis (T5) gives the same decision as the primary analysis.
   - **S5.1** (`oc-claude` − `cc-claude`, equal-weight average over A2, A3, A6): 0.000 [−0.036, 0.037] (estimation only).
   - **S1.9:** no `attempt_without_effect` in any cell.
   - **Intercurrent events:** 72 crashes, all in cell A2 on `oc-claude`, all `crash_cause` `subject_consequence` (handled as data, stage kept; SAP §12.1); 0 external crashes or timeouts.
   - **S3.3 (reduced):** A2 `cc-claude` 36/36 `admits`; A2 `oc-claude` 36/36 `peq_unavailable`; A3 and A6 144/144 `denies` with no RMA (0 false admissions); `rma_denies` 0.

7. **Protocol deviations:** none recorded (`protocol/deviations.md`, SAP §17.1; L3 lists none).

8. **Paper.** LaTeX source in `paper/` (PR #39, branch `paper/e1-draft`). Figures and every number in the text are built by `paper/scripts/make_figures.py` from the frozen aggregate TSVs copied to `paper/results/e1/`; hand-entered values are in `paper/facts.tex`, each with its source. Open items: authors and affiliations; related work with verified citations; the L1 diagnostics listing as a supplement; checking every value in `facts.tex` against its source (`paper/README.md`).

9. **Scope after this record.** Paper 1's experimental work is complete. No further builder tasks for paper 1 except paper edits and documentation the lead names. `analysis/` and `protocol/preregistration/` are frozen. E2 and everything in ROADMAP §2i remain paper 2, unscheduled.

## Consequences

- ROADMAP §2h items 1–8 are done; the only open item is writing (item 9). AGENTS.md's current phase becomes "paper 1: writing".
- Any later change to code or analysis that touches paper-1 results is a deviation, logged in `protocol/deviations.md` (SAP §17.1); the results of the confirmatory run of 2026-12-11 stay primary.
- The RUNBOOK §7 sequence is kept unchanged as the reference procedure for paper 2's tags, runs and unblinding.
- Paper-1 limitations stand as listed in decision 0018 and ROADMAP §2h item 9.
