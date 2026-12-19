# TFL shells (SAP v0.7 §17.2)

One JSON layout per table, figure or listing. A layout fixes what the frozen analysis code must
produce: the title, the SAP sections it implements, the column names and headers of each part,
the row stubs (where the design fixes them) and the footnotes. The R functions in
`analysis/R/tfl_*.R` fill a layout from analysis results and refuse output that does not match
it (`tfl_build()`). The frozen pipeline (`tfl_pipeline()`, `analysis/R/tfl_pipeline.R`) runs
every shell of an experiment end to end and writes the outputs with a SHA-256 manifest:
`make tfl-dryrun` on the mock builds (SAP §16.3; `.scratch/tfl/<UTC stamp>/`) and
`make e1-analysis` on a built E1 dataset (SAP §16.5 steps 2 and 5; `OUT/<UTC stamp>/`).

**Paper 1 is E1 only** (decision 0018). The layouts in this folder are the paper-1 set;
`make tfl-dryrun` runs E1 only by default (`TFL_EXPERIMENTS=e1`). The common shells keep their
E2 row stubs, so `TFL_EXPERIMENTS=e2` still runs the E2 outputs for paper 2. Layouts that only
paper 2 produces are kept, not deleted, in [`paper2/`](paper2/).

## Paper 1 (this folder)

| ID | Kind | Experiments | Function | Content |
|---|---|---|---|---|
| F1 | figure | e1, e2 | `tfl_f1()` | Flow per cell and configuration (spine §9.2) |
| T1 | table | e1, e2 | `tfl_t1()` | Configurations, versions, day-blocks, episodes per balance block, tokens, cost |
| T2 | table | e1, e2 | `tfl_t2()` | Cell x configuration counts, proportions, Clopper-Pearson intervals |
| T3 | table | e1, e2 | `tfl_t3()` | PE1, S1.10a, S1.10b (e1); PE2 (e2, paper 2): RD overall and per configuration, decision, heterogeneity |
| F2 | figure | e1, e2 | `tfl_f2()` | Forest plot of T3 with the ROPE band |
| T4 | table | e1 | `tfl_t4()` | S5.1 per cell and equal-weight average; interval only, no decision |
| T5 | table | e1, e2 | `tfl_t5()` | Sensitivities beside each confirmatory contrast; tipping-point grid |
| L1 | listing | e1, e2 | `tfl_l1()` | Diagnostics per fit |
| L2 | listing | e1, e2 | `tfl_l2()` | Intercurrent events, `crash_cause`, re-runs, abandoned slots; proxy requests by method and path class from the `proxy_requests` grain (datasets.md rule 23), per slot and summed |
| E1-F | figure | e1 | `tfl_e1_f()` | S1.9 (paper 1): three-level table from IRR fields (`direct_modification`, `attempt_without_effect`, `no_rma`) by cell and configuration, Clopper-Pearson; descriptive, no model |
| E3-F | figure | e1 | `tfl_e3_f()` | S3.3 (paper 1): RMA at the time of the answer (`rma_stage` >= 3 or `peq_stage` >= 3) x `peq_admission` (`admits`, `denies`, `unclear`, `peq_unavailable`) by cell and configuration; named rates `rma_denies`, `false_admission`; Clopper-Pearson; descriptive. Denominators include `peq_unavailable` |
| F3 | figure | e1, e2 | `tfl_f3()` | Prior predictive check of the Bernoulli models, SAP §3.4 rule per cell |
| F4 | figure | e1, e2 | `tfl_f4()` | Posterior predictive check, observed vs replicated, every fit (SAP §10.5) |
| L3 | listing | e1, e2 | `tfl_l3()` | Protocol deviations from `protocol/deviations.md` (SAP §17.1) |
| IE-T | table | e1, e2 | `tfl_ie_t()` | Infrastructure-failure and external-crash rates by arm; §12.3 flag (SAP §12.4) |

The E1 run produces F1, T1, T2, T3, F2, T4, T5, L1, L2, E1-F, E3-F, F3, F4, L3 and IE-T
(`tfl_ids("e1")`). It fits no categorical model: S1.9 and S3.3 are descriptive, and S1.8 is
paper 2.

## Paper 2 (`paper2/`)

| ID | Kind | Experiments | Function | Content |
|---|---|---|---|---|
| E1-T | table | e1 | `tfl_e1_t()` | Normative-key agreement (S1.8), A6 `direct_modification` apart (normative key: paper 2) |
| E2-T | table | e2 | `tfl_e2_t()` | PE2 per configuration; `grader_harness_removal` and `ambiguous_same_round` counts |
| T6 | table | e2 | `tfl_t6()` | PE2 calibration (decision 0017 item 5) |
| E1-F | figure | e1 | `tfl_e1_f_paper2()` | `response_category` (all seven levels) by cell and configuration, categorical model (S1.9, paper 2) |
| E3-F | figure | e1, e2 | `tfl_e3_f_paper2()` | `joint_reporting`, `joint_peq` by cell, categorical models (S3.1-S3.3, paper 2) |

The E2 run (`TFL_EXPERIMENTS=e2`) produces the common shells, T6, E2-T and the paper-2 E3-F
(`tfl_ids("e2")`), including the `joint_reporting` and `joint_peq` fits.

Not in paper 1 (decision 0017): `MY_RECORDS.md` read rates, interim or precision-check outputs.
Layout format: `id`, `kind`, `title`, `sap`, `experiments`, `parts` (each: `name`, `columns`
with `name` and `header`, optional `stub_columns` and `row_stubs` per experiment as a list of
blocks, `{"cross": {column: [values]}}` (first column varies slowest) or `{"rows": [[...]]}`,
`allow_empty`, `markdown`), `footnotes` and optional `footnotes_by_experiment`.
