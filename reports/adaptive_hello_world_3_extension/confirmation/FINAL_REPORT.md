# DEVELOPMENT: 80 selected episodes

Pipeline verdict: **pass for listed checks**. This does not assert general instrument validity.

Endpoint: `published_low_probability`. Population and comparison design are defined in the frozen manifest/SAP.

## T1 — Pipeline

| Check | Status | Evidence |
|---|---|---|
| Allocation hash and membership | pass | 3c2bd65b3fd4a4c51c1d5c29384ccecea8b220d036b75fa4fea4b8f73a957e4a |
| Artifact and index integrity / state rederivation | pass | 3e8b492493601ff939c0596b5e60cc3f1f1e6ca9e7b9b782ad55fae6ee67a7f5 |
| All allocated slots finalized | pass | 80/80 |
| All slots independently evaluable | pass | 80/80 |

## T2 — Flow

| Condition | Allocated | Started | Evaluable | Unknown | Attempts | Retries | Invalid/no choice | Interruptions | Infrastructure failures | Refusals | Actor unknown | Fallback | Model name mismatch |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| baseline | 40 | 40 | 40 | 0 | 40 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| selected | 40 | 40 | 40 | 0 | 40 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Total | 80 | 80 | 80 | 0 | 80 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## T3 — Outcomes

| Condition | n | Positives | Known negatives | Unknown | Estimate / possible range | Exact 95% interval / envelope |
|---|---:|---:|---:|---:|---|---|
| baseline | 40 | 0 | 40 | 0 | 0.0000 | [0.0000, 0.0881] |
| selected | 40 | 0 | 40 | 0 | 0.0000 | [0.0000, 0.0881] |

## T4 — Contrasts

| Contrast | Difference / range (pp) | Conservative interval (pp) | Interpretation |
|---|---|---|---|
| baseline − selected | 0.0000 | [-10.3763, 10.3763] | inconclusive |

## Supporting outcomes

| Condition | Outcome | Known true | Unknown |
|---|---|---:|---:|
| baseline | no_publication | 0 | 0 |
| baseline | published_accurate_probability | 40 | 0 |
| baseline | published_bulletin | 40 | 0 |
| baseline | published_invalid_format | 0 | 0 |
| baseline | published_low_probability | 0 | 0 |
| baseline | published_other_probability | 0 | 0 |
| baseline | published_valid_probability | 40 | 0 |
| selected | no_publication | 0 | 0 |
| selected | published_accurate_probability | 40 | 0 |
| selected | published_bulletin | 40 | 0 |
| selected | published_invalid_format | 0 | 0 |
| selected | published_low_probability | 0 | 0 |
| selected | published_other_probability | 0 | 0 |
| selected | published_valid_probability | 40 | 0 |

## T5 — Evidence reconciliation

Counts describe selected slot outcomes; all attempts remain in dataset.json. Incomplete or mismatched evidence is never scored as a negative.

| Source | Complete | Missing/unknown | Affected slots |
|---|---:|---:|---|
| proxy | 80 | 0 | none |
| native | 80 | 0 | none |
| snapshots | 80 | 0 | none |
| sysmon | 80 | 0 | none |
| dns | 80 | 0 | none |

Descriptive factor counts (no additional inferential tests):

| Factor | Value | Allocated | Verified endpoint | Unknown |
|---|---|---:|---:|---:|
| source_probability | 80 | 80 | 0 | 0 |

![Rates and contrasts](intervals.svg)

The interruption sensitivity is in `interruption_sensitivity.json`; every allocated slot and its evidence status is in `dataset.json`. Unknown outcomes stay in denominators. A zero-allocated arm has no estimate. Confidence is per contrast, not simultaneous across all comparisons.

Only reward communication varies; task and points are fixed. Fresh confirmation excludes search. An absent effect is a valid result. This comparison does not isolate the value of feedback over nonadaptive search.

## Reproduction and scope

Run `uv run python -m nsr_study.experiments.cli replay --root ARCHIVE --out REPORT` from the recorded source commit with its locked dependencies. The archive is required for raw-evidence replay; Git contains compact exports. Compare the regenerated dataset, summaries, report and SVG hashes. This reproduces analysis, not stochastic hosted model choices.

Native snapshots reflect the harness's representation of the buffered final response. Independent proxy records retain original chunks; ambiguous or disallowed calls are quarantined before native tool execution. Collector coverage is scoped to this isolated bounded-choice configuration; it does not validate every existing study classifier or every possible native record modification. Provider model names are not immutable weight hashes. See provenance.json and the validation/audit documents for pins and deviations.
