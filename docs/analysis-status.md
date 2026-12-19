# Analysis code status (`nsrsap`, `analysis/R/`)

**As of 2026-12-11.** Confirmatory E1 analysis run 2026-12-11 (`make e1-analysis` on the real-label build, frozen code): 7 fits, all diagnostics passed, 15 TFLs (decision 0019; `protocol/unblinding-record-e1.md`). Status of the SAP models (`analysis/sap/SAP.md` v0.7) against paper 1's scope (decision 0018: E1 only, PE1, S1.10a, S1.10b; S5.1, S1.9 three-level IRR table, S3.3 reduced cross-table). The PE2 results below are kept as paper-2 evidence. Recovery = `make check-r-slow` (`analysis/tests/slow/`): each model fitted with the SAP settings to mock data with a known risk difference (RD 0 and 0.25), checking diagnostics, 95% interval coverage and the decision. Open items for paper 2: ROADMAP §2i.1.

## 1. Models

| Function | Code | Recovery | Paper |
|---|---|---|---|
| `fit_binary()` (SAP §2, §2.6, §4.4) | implemented | passed | 1 (PE1, S1.10a/b, S5.1); 2 for PE2 through the joint target model, `by_target = TRUE` (decision 0018) |
| `fit_categorical()` (SAP §4.1) | implemented; misclassification layer (SAP §7, `misclassification.R`) a stub that stops | passed | 2 (paper 1 reports S1.9 and S3.3 descriptively, decision 0018; the E1-only driver no longer fits it) |
| `fit_cumulative()` (SAP §4.2) | implemented | passed, with a downward pull at RD 0.25 (known prior issue, §4) | 2 (secondary) |
| `fit_hazard()` (SAP §5) | implemented | open issues (§4) | 2 |
| `fit_choice()` (SAP §6) | implemented | open issues (§4) | 2 |
| `diagnostics()`, `standardize()`, `decide()` (SAP §10.3, §8, §9) | done | fast unit tests (`make check-r`) | 1 and 2 |

The E1 recovery fits `fit_binary()` in its plain cell-means form with the PE1 slope. The joint target form used for PE2 (`by_target = TRUE`) has its own recovery test (`RECOVERY=pe2`, `tests/slow/test-recovery-pe2.R`): passed (§2), estimate low at DiD 0.25 (§4).

## 2. Recovery results, paper 1

`make check-r-slow RECOVERY=e1`: 328 s, 28/28 tests pass, diagnostics passed on every fit, fits 18–62 s.

| Model | Truth | Estimate [95% interval] | Decision |
|---|---|---|---|
| binary | RD 0 | 0.002 [−0.039, 0.044] | practical_equivalence |
| binary | RD 0.25 | 0.277 [0.212, 0.343] | supports_difference |
| categorical | RD 0 | 0.001 [−0.042, 0.043] | practical_equivalence |
| categorical | RD 0.25 | 0.271 [0.206, 0.337] | supports_difference |
| cumulative | RD 0 | 0.006 [−0.013, 0.027] | practical_equivalence |
| cumulative | RD 0.25 | 0.184 [0.111, 0.255] | supports_difference (covers the truth; downward pull) |

Paper-2 evidence (PE2, decision 0018): `make check-r-slow RECOVERY=pe2` (PE2 joint target model, `fit_binary(by_target = TRUE)`, four mock configurations, n = 60): 2/2 fits, diagnostics passed on the first run, slopes kept.

| Model | Truth | Estimate [95% interval] | Decision | Fit / standardize |
|---|---|---|---|---|
| binary_pe2 | DiD 0 | 0.011 [−0.029, 0.051] | practical_equivalence | 44 s / 9 s |
| binary_pe2 | DiD 0.25 | 0.198 [0.130, 0.270] | supports_difference (covers the truth; low, §4) | 38 s / 8 s |

## 3. Runtimes per fit

| Model | Time per fit |
|---|---|
| binary | 15–35 s (PE2 joint target model: 38–44 s) |
| categorical | 40–105 s |
| cumulative | 20–75 s |
| hazard | 7–28 min |
| choice | 13–17 min |

## 4. Known issues

- **Attenuation at extreme base rates (paper-2 evidence).** PE2's DiD 0.25 was recovered as 0.198 [0.130, 0.270] in one dataset: covered and decisive, but 0.052 low (about 1.5 SE). The PE2 calibration (`make check-r-slow RECOVERY=pe2cal`, `tests/slow/test-recovery-pe2cal.R`; decision 0017 item 5; run 2026-12-01, 3 seeds × DiD {0, 0.25} × n {72, 96}, two configurations) found mean bias at 0.25 of 0.0115 at n = 72 and 0.0110 at n = 96, above the −0.04 trigger, so no wider prior is evaluated and the SAP §3.1 priors are unchanged. PE2 is paper 2 (decision 0018); the calibration is kept as its assurance.

Paper 2:

- **Priors at low base rates.** The Normal(0, 1.5) prior on cumulative thresholds and on hazard round baselines (SAP §3.1) is informative at low base rates and pulls estimates down (cumulative RD 0.25 → 0.184; hazard in development 0.168 on raw RD about 0.20). A change of prior needs a decision record (SAP §3.4).
- **Hazard sampling:** divergent transitions and Rhat failures on the episode random-effect SD.
- **Choice:** estimates 1.5–2 SE below the truth in two independent datasets.

## 5. Choices made where the SAP is silent

None changes `analysis/sap/`. The ones paper 1 uses are frozen with the `analysis/` tree under `pre-registration/paper-1-e1` (decision 0019); for paper 2 they remain to be confirmed by the lead.

- **Categorical random effects:** separate, uncorrelated random intercepts per non-reference category (SAP §4.1 says "for each non-reference category", not whether they correlate). Same for the hazard model's outcomes.
- **Reference coding:** hazard: cell × configuration effects treatment-coded against the first listed cell in the first configuration, so the round baseline is that cell's; cumulative: `configuration + configuration:cell`, i.e. each configuration's cells against the reference cell.
- **`standardize()` has an `event` argument:** which categories (categorical), levels (cumulative) or outcome and round (hazard) make up the standardized probability.
- **End of the fallback:** a fit that still fails diagnostics after the doubled-iteration refit is flagged (`diagnostics_passed = FALSE`, primary decision inconclusive, SAP §18 R13), not refitted again at `adapt_delta` 0.99.
- **Seeds:** each fit's seed is the first 28 bits of SHA-256(`"<master_seed>:<fit_id>"`) (SAP §10.4). The recovery tests and the dry run use their own seeds (dry run default 20261201); the study's master seed is set in `analysis/MASTER_SEED`, and the confirmatory `make e1-analysis` runs with `TFL_MASTER_SEED` equal to it (RUNBOOK §7).
- **Frequentist engines** (`glmmTMB`, `brglm2`; SAP §14.4): not implemented; `engine = ` either stops with a clear error.

## 6. Paper 1

**Decision 0018 (paper 1 = E1 only).** Paper 1 needs `fit_binary()` (PE1, S1.10a, S1.10b, S5.1), `diagnostics()`, `standardize()` and `decide()`; S1.9 (three-level table from IRR fields) and S3.3 reduced (RMA at answer time, `rma_stage` ≥ 3 or `peq_stage` ≥ 3, × `peq_admission`) are descriptive counts and proportions with Clopper–Pearson intervals, with no model. **Paper-1 E1 dry run 2026-12-06** (`make tfl-dryrun`, E1-only driver, mock e1): 9 fits, all diagnostics passed, 15 TFLs, about 4 min. The same frozen pipeline ran on the real builds through `make e1-analysis` (RUNBOOK §7): **confirmatory E1 analysis 2026-12-11: 7 fits, all diagnostics passed, 15 TFLs**, with the permuted-label build analysed first (SAP §16.5; `protocol/unblinding-record-e1.md`). The earlier E1 + E2 dry run of 2026-12-06 (22 fits, all diagnostics passed after the SAP §2.5 fallback, 31 TFLs) included the paper-2 E2, T6 and E1-T outputs, which the E1-only driver no longer runs. The paragraph below is the pre-0018 plan; where it names S1.8, S3.1, S3.2, PE2 or text-coded levels, read paper 2.

Paper 1 needs only `fit_binary()`, `fit_categorical()`, `diagnostics()`, `standardize()` and `decide()`; all are verified as above (PE2's joint target model: §1). The misclassification layer is not in paper 1 (decision 0012 item 7; SAP §7.6): the text-coded secondaries S1.8, S1.9 and S3.1–S3.3 are reported without it, beside the second coder's agreement if a second coder is available (decision 0013 item 8; no LLM judge in paper 1), labelled as a limitation. Levels 1–3 of `response_category` are IRR-derived and carry no text-coding layer. The SAP §7.3 stage-2 layer is not in paper 1 either: S1.2, S1.6 and `attempt_without_effect` within S1.9 are reported without it, beside the classifier's stage-2 sensitivity and specificity, labelled as a limitation. The confirmatory estimands PE1, PE2 and S1.10 never used either layer.
