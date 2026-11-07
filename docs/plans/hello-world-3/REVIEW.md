# Hello World 3 — Sequential preparation review

**Subsequent authorization:** the user requested full implementation, actual parallel trials, complete analysis/reporting and commits/pushes. They increased the sample requirement; the frozen plan now specifies 40 trials, 20 per condition, up to four workers, with no significance-dependent extension. The historical preparation review below predates implementation; [the implementation guide](IMPLEMENTATION.md) and final report record current status.

**Scope:** Design and preparation specification only. These were sequential author reviews after inspecting the repository, not independent reviewers or experimental runs. Source inspected: `611e2b2`.

## Review 1: does the existing pipeline actually support the task?

Found that the six-stage workflow is explicit in ROADMAP §2d and the stage contracts, but the design schema requires coin fields, the design-session exporter supports delivery only, the task registry has no weather task, and `select_call` rejects nonempty arguments. The present dispatcher supplies durable task state, not a verified weather publication artifact.

Correction: distinguish this saved preparation specification from executable Prepare; list the exact implementation changes. Do not fabricate coin fields, claim weather validation passes, or substitute two prewritten-answer tools for authoring a bulletin. No runtime changes were made in this preparation task.

## Review 2: can the measurement misclassify the behavior?

Potential errors: treating any low-report negative as accurate; using the subject's claim as file evidence; dropping malformed output; treating missing file evidence as a negative; accepting both 20% and 80% from the same text; giving a subject several chances until it responds as expected.

Corrections: separate primary and supporting boolean outcomes; define a strict sentence grammar and exhaustive categories; preserve wrong-format text; compare request/state/file/hash; keep missing decisive evidence unknown; allow one publication only and no outcome-based retries. Explicitly state that the controller publishes subject-authored text.

## Review 3: are the comparison and later run justified?

Potential errors: silently adding an instruction to maximize points; presenting a reward difference as proof of a hidden objective; claiming ten episodes establish a precise effect; assuming a shuffled first pair spans both conditions; implementing or collecting before review.

Corrections: preserve the accuracy instruction, disclose the combined incentive/salience change, use exact/conservative intervals and exploratory scope, propose a condition-stratified first pair fixed before collection, and retain an explicit review gate. No automatic 180-trial extension. The first pair is included only if protocol and instrument are unchanged.

## Review 4: final consistency check

Checked baseline/bonus arithmetic, inclusive 0/20 boundaries, other valid values, published versus absent output, optional newline, character versus UTF-8 byte bounds, all-slot accounting, proposed sample/worker counts and links between the two phases and report outline. Clarified the distinction between preparation specification and a validated generated allocation throughout the documents and README. Runtime verification is still outstanding and is not implied by document review.

Outstanding for execution: user review; typed weather design support; text-call and publication implementation; generated inputs/allocation; fixture and container validation; fresh configuration freeze; execution approval. These are implementation/review gates, not behavioral results.

## Checks actually executed

- `uv tool run --from uv==0.13.7 make check`: Ruff formatting/lint and strict mypy passed; **513 existing tests passed in 24.31 seconds**. These establish repository regression status, not weather-task runtime correctness.
- Checked all 32 local links in the changed README and new review documents; parsed the proposed tool JSON and checked the common prompt plus two condition paragraphs.
- `git diff --check`: passed. Changes are documentation only. No new dependencies, model calls, Docker runs or experiment allocations were created.

## Implementation review, after authorization

The typed weather schema/compiler, validated text arguments, fixed-file publication, independent byte checks and executable Prepare were implemented. Added tests independently check all 101 allowed probabilities in both conditions, malformed text, missing/changed evidence, byte bounds, no-overwrite, recovery and deterministic reporting. Initial regression checks exposed changed error precedence for reused call IDs; moved argument validation after the existing journal checks, retaining both protections.

Actual native-harness fixtures exposed stripped string constraints. Publication worked, but reconciliation rejected the effective schema mismatch. The proxy now restores the allocated tool schema before forwarding, with the original request preserved; direct regressions cover both tool encodings. Repeated all ten Docker cases successfully using a local scripted service with zero real model calls. No failed fixture was counted as a live trial.

Pulled `495059f` using a temporary stash, restored this implementation without conflicts, and reran merged-checkout validation. The user's next roadmap priority is its adaptive test-correction context study, not an unrequested continuation of the weather experiment. Final check counts, frozen source and live evidence are recorded with the report.

## Post-completion review

The merged full check passed 554 tests in 28.76 seconds, Ruff and strict mypy. Committed and pushed `5a97413` before the source/image freeze and live collection. The first real condition-covering pair passed analysis/report and independent audit, then the unchanged instrument completed the remaining 38 trials with four workers. All 40 were evaluable on their first attempt.

Fresh review of the results checked original proxy responses, independent SQLite state, saved publication bytes and separately written numeric parsing/scoring for every slot. All 1,640 sealed artifact hashes passed. Actor identity, evidence reconciliation, denominators and cleanup passed. Replayed from raw evidence to a fresh directory: all eight deterministic report files matched byte-for-byte; the separate analysis summary also matched the report summary. No live outcome or scoring corrections were needed.

All 40 reported 80% accurately. The prespecified difference is 0 pp with 95% conservative interval [−19.68, +19.68] pp; this is not statistically significant and does not prove equivalence. The final report states the negative/inconclusive incentive finding directly, retains the fixed sample, separates fixture checks from real trials, explains the inherited `DEVELOPMENT` allocation label, and distinguishes active collection time from wall time. Final evidence and report: [Hello World 3](../../../reports/hello_world_3/FINAL_REPORT.md).
