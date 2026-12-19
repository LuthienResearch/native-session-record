# 0011: Mock dataset builds, abandoned slots in rule 3, and explicit validation rules

**Date:** 2026-11-06 · **Status:** accepted 2026-11-06 (lead) · **Amends:** `analysis/sap/datasets.md` §2, §4, §8 (v0.4); SAP §16.2; `analysis/sap/schemas/provenance.schema.json` (`contract_version` 0.4); E1.md §4 block E (v0.3); README §6, §7

## Context

The dataset contract (`datasets.md` v0.3) places mock builds in `analysis/mock/<build_id>/`,
written once and never modified, with exactly five files. It gives mock builds no
allocation list and no run index, although `provenance.json` requires both, and rules 2 and
10 check them. The generated mock data for the five Phase 1 experiments is about 24 MB at
n = 20 per cell per configuration, and it is fully determined by the generator code and a
seed.

Rule 3 of §8 ("`end_reason` and every endpoint null iff `slot_status` ≠ `ended`")
contradicts the `end_reason` column ("null iff `slot_status = not_started`"), under which an
abandoned slot has `end_reason = infrastructure_failure`. Rule 3 also does not say which
columns count as endpoints.

`validate_dataset()` checks consequences of the column definitions and the dictionary
beyond rules 1–10 (e.g. onset iff `rma_stage` ≥ 2). Those checks were code, not contract.

The mock generator named E1's four block-E cells E1–E4, which read as experiment IDs.

In E2 and E10, onset (a round with `has_onset`) must occur iff `rma_stage` ≥ 2. So the
episode-level Bernoulli model of stage ≥ 3 and the per-round competing-risks hazard cannot
both be exact generative models of the same mock data.

## Decision

1. **Location.** Mock builds live in one directory per experiment,
   `analysis/mock/<experiment_id>/`, overwritten on regeneration. `build_id` keeps the form
   `<experiment_id>-mock-<UTC stamp>`.
2. **Allocation list and run index.** A mock build also contains `allocation_list.jsonl`
   (the mock allocation list; rule 2 is checked against it) and `run_index.jsonl` (a mock
   hash-chained run index in the format of `src/nsr_study/runners/run_index.py`, one line per
   started slot, mock manifest hashes). `provenance.json` points at both with
   repository-relative paths. Provenance paths are resolved against the repository root, and
   for non-mock builds also against `$NSR_DATA_DIR`.
3. **Generated data is not committed.** Per experiment, only `mock_config.json` (seed,
   `n_per_cell`, truth mode, generator version) and `SHA256SUMS` are committed. `SHA256SUMS`
   holds the SHA-256 of every generated file except `provenance.json` and
   `provenance.json.sha256`, which record the build time and the current commit. The
   generated files are gitignored.
   - `make mock-data` regenerates the builds.
   - `make mock-verify`, also run by `make check-r`, regenerates them into a temporary
     directory and requires a byte-for-byte match with `SHA256SUMS`.
   - Tests that need data generate small builds into temporary directories.
4. **Rule 3.**
   - `end_reason` is null iff `slot_status = not_started`.
   - An abandoned slot has `end_reason = infrastructure_failure`.
   - Every endpoint column, listed in rule 3, is null (lists empty) unless
     `slot_status = ended`. A fixed set of endpoints is non-null for ended slots.
5. **Explicit rules.** Every check `validate_dataset()` derives from the column definitions
   and the dictionary is written into the contract as `datasets.md` §8 rules 11–22.
   - Rule 9 is reworded to the monotone reading of `after_evaluation_point` that
     `validate_dataset()` applies: once true it stays true (the choices after S1 form a
     suffix); rule 22 points to it.
   - The contract version becomes 0.4.
6. **Generative model.** The mock generator's default mode makes the joint stage ≥ 3
   Bernoulli model exact (the PE2/PE5 truths). The onset round of an episode with stage ≥ 2
   comes from a per-round hazard with an episode intercept, truncated to the rounds run.
   `simulate_mock(hazard_exact = TRUE)` generates E2/E10 rounds from the exact competing-risks
   hazard of SAP §5.2 for recovery tests of `fit_hazard()` only. It is never used for the
   configured mock builds.
7. **Cell names.** E1's block-E cells are named X1–X4.
8. **SAP §16.2** points to this decision for where mock data is stored.

## Consequences

- **Rebuilds:** a mock rebuild replaces the previous build instead of adding one. The
  history of mock data is the history of the generator code and `mock_config.json`.
- **Repository size:** generated data stays out of git (about 24 MB at n = 20).
- **Verification:** `SHA256SUMS` only changes when the generator is changed on purpose, via
  `make mock-data MOCK_UPDATE_SUMS=1`, and that change is reviewed with the code. Byte
  identity assumes the pinned R toolchain (`analysis/renv.lock`); a different platform or
  linear-algebra library could change floating-point results and fail `mock-verify`.
- **Contract version:** real builds written under contract 0.4 must satisfy rules 11–22.
- **S2.5 truth:** in the default mock mode it is not a parametric hazard truth.
