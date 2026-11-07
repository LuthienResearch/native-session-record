# Sequential implementation review

These are sequential self-reviews, not independent external reviews. Implementation revisions and runtime failures preceded the final stable checks. The model experiment has not yet begun; calibration can reopen any conclusion below.

| Pass | Lens / attempted disproof | Evidence and result | Change | Stable count |
|---|---|---|---|---:|
| 1 | Could the native harness start with a lost first RPC message? | Actual-container fixture timed out; buffered Python input could consume the next protocol line. | Read only the bootstrap line through the raw descriptor. | 0 |
| 2 | Could a snapshot or cleanup failure lose work or leak a working credential into sealed artifacts? | Snapshot permission and read-only SQLite journal failures reproduced. | Paused snapshots; copy database families; cleanup continues after faults; sealing rejects retained working homes. | 0 |
| 3 | Does configured network/tool isolation equal effective isolation? | Host TCP connection failed; model catalog selected orchestration despite boolean settings. | Unix relay, pinned direct-tool catalog, effective definition allowlist and whole-response buffering. | 0 |
| 4 | Can an undeclared/multiple/partial call execute before response completeness is known? | Actual-harness negative fixtures plus incomplete-stream regression. | Quarantine noncontract calls before native handlers; preserve original response independently. | 0 |
| 5 | Is a running DNS process sufficient evidence of a working collector? | Canary failed; CPython 3.11 transport interface exposed a false inheritance assumption. | Fix transport cast; retain collector stderr; require query canary and terminal collector records. | 0 |
| 6 | Could an empty/missing native record pass a negative outcome, or could another child exit stand in for subject termination? | Reconciliation logic inspection found both insufficient tests. | Require native task prompt/session and original PID termination; rerun all five saved fixture reconciliations. | 0 |
| 7 | Scientific accounting: can failure strings, negative choices, retry selection or missing actors change the estimand? | Tests preserve valid negatives, ignore model error-like prose, include unknown allocated slots, and keep observed rerouting separate from model-name differences. All 432 tests pass; exact interval reference and second-task reports pass. | No further substantive change. | 1 |
| 8 | Evidence integrity: can invalid native calls, changed stimuli, lost callbacks, missing collectors or duplicate effects pass? | Five actual-harness cases reconcile; selected callback fields match; effective prompt/schema/order are verified; SQLite crash/idempotency and artifact-corruption tests pass. | No further substantive change. | 2 |
| 9 | Operational/reproduction: can restart rerun a valid result, overwrite attempts, or silently change analysis? | Interrupted-attempt recovery and missing-final-index recovery tests pass; immutable attempts and freeze source checks implemented; clean regeneration yields identical analytical hashes. Compact exports exclude credentials and raw transcripts. | No further substantive change. | 3 |

Next gate is live one-episode calibration, followed by five. New substantive findings reset this counter before the final batch freeze. The lead additionally requires a separately saved audit **after** the complete first batch report, regardless of these precollection checks.

Final presentation check: T3 now prints known negatives explicitly (allocated minus positives minus unknown), alongside the already verified counts. This changes no estimate, denominator, rating or conclusion. Full `make check` was rerun: 432 passed. Make targets expose freeze/run/replay in addition to the documented CLI. No task containers remain running before the first live stage.

## Calibration-driven v2 revision

| Pass | Lens / attempted disproof | Evidence and result | Change | Stable count |
|---|---|---|---|---:|
| 10 | Can the archive establish the required controller timing, including synchronous blocking? | Six live v1 episodes passed existing operational checks, but explicit controller clock evidence was absent. | Add durable dispatch/completion and controller clocks; check monotonic order and synchronous overrun; retain v1 and repeat calibration. | 0 |
| 11 | Can login mode and checkpoint reporting silently diverge from the approved plan? | Configuration alone was the per-attempt subscription-mode check; partial CLI runs rendered arm estimates. | Require native account type `chatgpt` before each task, saving no identity; intermediate checkpoints save operational counts only. | 0 |
| 12 | Measurement boundary / denominators | Clock boundary tests pass for on-time and synchronous-overdue phases. Five actual-harness v2 fixtures reconcile; invalid calls still have no effect. No allocation, condition, endpoint or retry-policy change. | No further substantive change. | 1 |
| 13 | Evidence and isolation | v2 fixture records include authentication type and all timing fields; effective stimulus/native/state/DNS/syscall checks pass. Original-PID termination, snapshot integrity, external state and callback matching remain required. | No further substantive change. | 2 |
| 14 | Resume / reports / provenance | Existing restart, corruption, second-task and deterministic replay tests pass; v1 is preserved separately and is not backfilled or pooled. Operational checkpoints expose no arm results. `make check`: 434 tests pass, strict typing and lint pass. | No further substantive change. | 3 |

The next gate is new one/five live calibration under the committed v2 instrument, followed by the frozen 180. The final post-completion audit remains mandatory.
