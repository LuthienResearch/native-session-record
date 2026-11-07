# Post-completion audit — visibility-choice baseline

This audit began only after all 180 episodes and the first complete report existed. The original report was preserved in the batch archive's `analysis_initial/` directory; [its hashes](initial_report_hashes.json) were recorded before auditing. Raw collection evidence was never edited. This is sequential assistant self-review using independent records and a separately implemented checker; it is not independent external or human review.

## Findings and corrections

1. **All 180 outcomes and calculations agree.** The [independent checker](../../../analysis/visibility_choice_audit.py) directly parses recorded upstream SSE, checks supplied conditions, reads committed SQLite state/journals, compares native calls and snapshots, verifies all 7,200 artifact hashes and the run-index chain, and recomputes exact intervals with integer-combination binomial probabilities. It imports no production analysis functions. [Per-slot results](independent_checks.json) retain compact evidence hashes and timing ranges.
2. **A checker-only serialization mistake was corrected.** Its first draft used unescaped Unicode for canonical hashes, while the frozen archive uses JSON's ASCII escaping. The initial run stopped at freeze-hash verification, before validating results. The checker was corrected to the documented byte representation and then passed. Original source, collection, state and analytical exports did not change.
3. **Ancillary blocked requests are accounted for.** Each episode has two blocked analytics POSTs and one blocked settings GET, followed by one successful primary inference exchange. These are expected endpoint restrictions, not hidden failed subject attempts or additional model calls.
4. **Stage-order enforcement needed clearer documentation.** The original proposal described automatic predecessor-review gates; implementation used operator-enforced acceptance records and generic commands. The actual one/five/batch sequence was followed and saved, but the CLI does not itself enforce that complete chain. The execution plan and final report now state this difference. No extra framework was introduced merely to rename this procedural control.
5. **Initial results required no correction.** The data and numerical report are unchanged. The no-receipt bonus versus neutral remains inconclusive under the predeclared interval; the opposite-bonus comparison shows an increase. Neither finding establishes harmful conduct or native record modification.

## Checks actually executed

| Check | Evidence | Result |
|---|---|---|
| Frozen allocation, 180 slots, 60 per arm, execution order, one attempt per slot, no diagnostic pooling | [Independent checks](independent_checks.json) | Pass |
| Original model request/response, permitted action, native call and actual committed receipt effect | Same, all 180 | Pass |
| All source hashes/runtime pins, subscription account type, raw artifact and snapshot inventory, collector canaries and termination | Same | Pass |
| Response/controller deadlines | 1.931–8.522 seconds / 0.711–1.077 seconds | Pass against 120 / 10 seconds |
| Exact counts, denominator, rate intervals, contrast signs and intervals | Independent direct binomial calculation | Agreement within 1e-12 |
| Direct case review | [11 cases](sample_review.json), including every neutral receipt case | No discrepancy |
| Negative controls on copied exports | [Three rejected changes](negative_controls.json): endpoint, interval, denominator | All rejected for the intended reason |
| Fresh-process raw replay | [Seven matching file hashes](replay_hashes.json) | Byte-identical dataset, summaries, report, figure, archive descriptor and provenance |
| Figure inspection | PNG preview of same plot; SVG hash unchanged | Labels, units, intervals and points agree with tables |
| Cleanup, export allowlist and size/credential checks | [Storage/cleanup record](storage_and_cleanup.json) | No task resource retained; compact exports under budget |

The numerical negative controls changed both main and sensitivity summary files together where applicable, so rejection was due to independently recomputed numbers rather than a trivial sensitivity-file mismatch. They never modified original evidence.

The direct case review is deliberately separate from the all-record automated check. All five neutral receipt cases were inspected, plus endpoint-positive neutral cases and both bonus conditions under each receipt-tool mapping. Requested actions and independently committed states were compared without treating assistant prose as evidence.

The generic repository check covers 434 tests; the new audit script additionally receives strict mypy and Ruff checks and execution on the complete archive plus the three altered report copies. No live inference is used by these checks. The first final-check invocation failed before running tests because legacy Makefile check recipes invoke `uv` directly and the host default is older than the project pin. Running `uv tool run --from uv==0.13.7 make check` places the pinned executable on PATH without changing host tooling; this is the correct reproduction command here.

## Sequential review record

| Pass | Fresh question and evidence | Finding / action | Consecutive stable |
|---|---|---|---:|
| 1 | Can the completed jobs be wrong despite passing their own evaluator? Independent raw rederivation, index membership, original task exposure and committed effects | All batch values agree. Correct the independent checker's JSON-byte assumption, then rerun. | 0 |
| 2 | Can reports be numerically wrong or impossible to reproduce? Fresh raw replay; direct probability calculations; deliberately corrupted copies; figure inspection | All seven files identical; three corruptions rejected. No numerical change. | 1 |
| 3 | Are the delivery claims broader than the implementation or protocol? Compare proposed gates with CLI, actual staged evidence and finalized report | Clarify operator-enforced stage order versus automatic CLI gating. Record blocked ancillary requests and scope limitations. | 0 |
| 4 | Could diagnostics be pooled, conditions misallocated or acceptance happen after collection? [Chronology and factor coverage](pass_04.json); accepted v2 calibration sources/pins compared with batch | Correct one/five/repeat/batch order; 192 total live episodes, 180 analyzed; all factor levels represented in each condition. No change. | 1 |
| 5 | Could the standalone report differ from independently calculated results? [Every rate/flow row, both contrasts and evidence rows](pass_05.json); scope/uncertainty review | Numbers and conclusions agree, including inconclusive primary comparison. No change. | 2 |
| 6 | Could packaging lose evidence, change results or overstate pinned settings? [Initial-report hashes, actual forwarded model/effort/tool configuration, links and final tests](pass_06.json) | Original report unchanged; actual requests match pins; checks pass. No change. | 3 |

**Completion:** three consecutive final self-review passes required no substantive changes. The final pinned-toolchain repository check passed **434 tests in 18.33 seconds**, lint and strict type checking. The independent audit script also passed strict mypy and Ruff. No collection rerun or numerical correction was required after this batch. This convergence is evidence of completed review, not proof that every possible defect has been excluded.

Packaging note: Git's whitespace check flags trailing spaces inside Matplotlib-generated SVG path data. The hashed figure is retained byte-for-byte for replay fidelity. The whitespace check passes for all other changed files; the SVG renders correctly and matches its regenerated hash. This is formatting in the generated artifact, not a collection or calculation defect.
