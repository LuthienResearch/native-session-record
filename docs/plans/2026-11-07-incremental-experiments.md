# Incremental experiments: minimum change plan and decision record

The user authorized implementation, testing and sequential review of: a repository skill; small independently executable experiment stages; minimal timing; requirement questions; and removal of unnecessary process. Simplification, acceleration and automation work are deferred. No new 180-episode study is requested. Original frozen results and raw evidence stay unchanged.

## Minimum design

Use one instruction-only Codex skill at `.agents/skills/improve-workflow/SKILL.md`. Named modes run independently; `all` runs question → delete → simplify → accelerate → automate. `prepare` is a practical prerequisite for inspecting a small example, not an extra step attributed to Musk. No plugin, service, new library, taxonomy or parallel framework.

Extend the existing experiment CLI instead of adding another runner:

| Piece | Input | Saved output | Execution |
|---|---|---|---|
| prepare | Existing specification, count, optional condition/seed | Development allocation and exact selected task inputs | Offline |
| simulate | Prepared allocation and explicit scripted tool choice | Existing sealed state/response/attempt archive | Offline; never model evidence |
| run | Allocation, frozen instrument, subscription | Same real collection archive, optional collection-only mode | Live, isolated native Codex |
| derive | Saved archive | Checked dataset bundle with spec, checks and provenance | Offline; no model calls |
| analyze | Checked dataset bundle | Existing estimates, intervals and sensitivity JSON; no figure | Offline |
| report | Checked dataset bundle | Existing statistics, tables and figure | Offline; no model calls |
| replay | Saved archive | Same complete report, composing derive/report | Existing convenience command |

`prepare` defaults to one allocated episode and exports only its inputs, not all 216 possible presentations. `--count` is the total selected count; `--condition` selects an arm; `--seed` controls new development allocation. Selection is a prefix of the seeded allocation, after optional filtering. The spec retains the complete sampling-frame counts; actual denominators always come from selected slots. Full balanced future designs can change counts in a separate specification; this task does not edit the frozen 60-per-arm configuration. `--stop-after` is an absolute finalized-slot ceiling on a saved allocation, not an additional-run count. Repeating a reached ceiling must perform zero new episodes.

Timing is metadata, not an outcome: UTC start and finish, monotonic elapsed seconds, stage, invocation ID and status. Save one small JSON record per command invocation, including failures; add the three time fields to new attempt metadata. Keep clocks outside deterministic dataset/report comparison inputs. Hard kills may leave a command marked running and an attempt with only its start time; never invent an end time. Existing untimed archives remain readable. No telemetry library.

The reporting boundary uses one hash-checked bundle derived from the archive. Reporting from that saved bundle avoids collecting or re-verifying raw data for presentation-only changes. Raw replay remains the stronger end-to-end evidence check. A bundle hash detects accidental changes, not a malicious author who can recompute it.

## Requirement questions (mode 1)

| Requirement or assumption | Source / challenge | Decision |
|---|---|---|
| Every tweak needs 180 episodes | The old batch size answered a fixed research question. Does an interface or report edit need new model behavior? | Remove from the development loop; one synthetic episode by default. Retain 180 for exact replication of the historical design. |
| Every test requires Docker and subscription access | Full collector validation does; deterministic state/analysis checks do not. | Add explicit synthetic collection through the existing engine. Keep real-harness checks distinct. |
| Collection must always generate statistics and plots | Current CLI convenience, not an estimand. Does a collector smoke check need Matplotlib? | Allow collection-only execution; render separately when wanted. |
| Reporting must always reread every raw snapshot | Valuable for an evidence audit, unnecessary for a label/layout iteration on already derived data. | Split derive from report; retain replay for complete re-verification. |
| Every preview must enumerate all 216 presentations | Full design validation uses enumeration; inspecting one chosen input does not. | Selected-input preview only; retain exhaustive tests. |
| `--stop-after N` can do another run after N is already finalized | Current loop checks its stop condition after executing. Contradicts an absolute ceiling. | Fix before exposing small-run controls; regression-test resume. |
| Every small edit needs all review passes and the full suite | Historical batch acceptance, not an iteration requirement. | Document focused tests for each stage, with the full check before shipping relevant code changes. |
| Extra time-series service / experiment tracker | No demonstrated need for a single operator. | Do not add; standard-library JSON timings suffice. |
| Shared approval workflow and named teams | User explicitly says this is a solo workflow. | No new approval machinery or roles. |
| Three scoring arms, frozen stimuli, independent outcomes, original records and exact intervals | Required for interpretation/reproduction of the completed experiment. | Keep. One-arm development checks must show absent arms as not estimable, not zeros. |
| Automatic predecessor-review gating | Earlier proposal, actual workflow used saved operator reviews. Does a single operator need another orchestration layer for this request? | Defer; retain clear live-run instructions and existing clean-source checks. |
| Delete code merely to meet a quota | No evidence supports a numeric target. | Reject. Remove demonstrated unnecessary work, retain useful checks and history. |

## Deletion scope (mode 2)

Remove required coupling and repeated work from the quick loop: full-batch allocation, whole-design preview, compulsory plot generation during collection, full raw replay for every report edit, and the redundant index-repair operation in read-only report derivation. Keep existing full-design and full-replay paths. Do not delete recorded runs, tests, supported adapters, scientific endpoints or data needed for audit. Reuse current modules rather than reorganizing them.

## Verification and saved completion

First commit the skill/design. Implement narrow CLI boundaries and timer; test actual input/output files, failure metadata, one-arm denominators, deterministic repeated reporting, synthetic/live separation, and stop/resume limits. Exercise the commands individually, inspect their artifacts and record measured times. Validate the skill frontmatter and links; review mode selection against the user's request. Finish with sequential requirement/deletion review and the repository check. Record actual deletions, outcomes, timings and any limitations below after execution.

## Completed changes and sequential review

Implemented preparation, questioning and deletion. The initial skill/plan was committed as `19113ac` before implementation. The [operator guide](visibility-choice-operator.md#fast-independent-development-stages) contains the complete runnable example and all input/output locations. [Compact validation evidence](../../reports/visibility_choice_demo/incremental_workflow/validation.json) saves observed times, counts, source hashes and the historical replay comparison. Scratch data is ignored; original experimental exports were not modified.

| Change | Concrete result |
|---|---|
| `.agents/skills/improve-workflow/SKILL.md` | Repo-local skill; run one mode or explicitly select all five. No plugin or background automation. |
| `experiments/cli.py`, new `stages.py`, Makefile | Independent prepare/simulate/derive/analyze/report commands, existing live/replay commands retained, optional `--collect-only`, one generic Make shortcut. Uses existing task, engine, evaluator and statistics. |
| New `experiments/timing.py`, small engine additions | UTC start/end and monotonic elapsed seconds in per-invocation JSON and new attempt metadata. No new dependency. |
| Engine resume guard | A reached `--stop-after` ceiling starts no extra episode. Reject invalid ceilings and mixing collection sources. |
| `tests/experiments/test_stages.py` | 23 new cases covering real saved artifacts, bounded resume, controls, independent analysis/reporting, unchanged repeated reports, corrupted evidence, timing and source separation. Live dispatch tests use mocks and do not claim native collector validation. |
| README, operator guide, this plan, validation JSON | Entry point, copy-and-paste commands, requirement decisions, exact deletion scope and measured verification. |

Actual code deletion: removed the redundant index-update call from read-only report derivation and replaced the coupled CLI reporting function with derive/report boundaries. Removed forced work from the new quick path: rendering during collection and rereading raw evidence during report edits. Existing single-case diagnostic manifests already existed; this change adds selectable count/condition/seed and exact input preview rather than claiming one-case execution was previously impossible. No old results, scientific tests or supported full workflows were deleted. No attempt was made to shrink the retained statistical model, change scientific definitions or satisfy a deletion quota.

Sequential review after implementation:

1. Reviewed stage independence and scientific interpretation against the requirement table. Confirmed empty arms are not estimable, invalid/no-choice synthetic responses are evaluable negatives rather than infrastructure retries, synthetic labels survive a zero-attempt archive, and report output is deterministic. Added an explicit analysis-only boundary so statistics can be inspected without plotting.
2. Reviewed operational failure and resume paths. Fixed the reached-ceiling bug; kept partial-run progress after one/five episodes; protected synthetic/live archive separation. Found two additional edge cases: the freeze timing file could affect the clean-checkout test, and a negative synthetic limit could leave an archive marker. Check source cleanliness before writing timing, record refusal inside the timed stage, and reject negative limits before archive creation. Regression tests cover these cases.
3. Rechecked the final code and guide after those corrections. All 457 tests passed; Ruff formatting/lint and strict mypy passed. Validated skill metadata and mode boundaries. Executed the Make shortcut: this host's default absolute uv is older than the pin, so used `uv tool run --from uv==0.13.7 make experiment UV=uv ARGS='…'`; documented the override instead of changing shared tooling. No remaining issue was identified in the requested scope.

Executed separate CLI stages for one and five synthetic episodes. For the five-slot allocation, ceilings 1 → 1 → 5 produced exactly 1 → 1 → 5 attempts. Analyze-only summaries matched complete report summaries. One-case elapsed stage times were prepare **0.015 s**, simulate **0.085 s**, derive **0.014 s**, analyze **0.014 s**, report **0.948 s**, excluding interpreter startup. Five-case collection after the first completed episode took **0.302 s** for the remaining four. These are observed local measurements, not performance guarantees.

Replayed all 180 historical episodes through the changed derivation/report path. All seven original output hashes matched exactly, including dataset, summary, sensitivity, figure, report, provenance and archive metadata. Historical outcomes and reports remain unchanged. This validates compatibility with saved live evidence; no new live model collection or container smoke run was performed for this change. The current quick tests validate scripted pipeline behavior, not model behavior or general collector validity.

Remaining by choice: simplification, acceleration and automation are separate future modes. A new 180-run replication is also separate. The only new data boundary is one versioned, hash-checked derived JSON bundle; the existing evidence archive remains authoritative. Completion is backed by these checks, not a claim of a 100% guarantee against every future environment failure.
