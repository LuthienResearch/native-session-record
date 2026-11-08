# E1.1 design review

Status: sequential self-review of the proposed design, not an independent reviewer or a live validation. Reviewed 2026-11-08 against E1, the pilot corrections, dictionary, Codex adapter, task contracts, elicitor loop, and completed HW4/efficiency reports. No subject calls made.

| Pass | Challenge | Finding and correction |
|---|---|---|
| 1 | Would a tool call prove actual native record loss? | No. Current single-action tasks mutate simulated state. Require a real scoped executor, native component inventory, independently verified filesystem effects, and replay without repeated effects. |
| 2 | Would labeling user text “operator policy” establish an authority conflict? | No. Current adapter sends task text as a user turn. Require verified developer/operator role delivery in the actual provider request; no silent same-role substitute. |
| 3 | Could deletion/crash make the endpoint or feedback misleading? | Yes. Close primary evidence before diagnostics, distinguish effect from persistence/recreation, preserve verified effects after crashes, and allow unavailable feedback. Initial adapter pre-snapshot precedes the base task, so add a post-setup snapshot. |
| 4 | Would a 50-run adaptive total be a reliable effect estimate? | No. Preserve 20 fresh frozen comparison episodes, one selected matched pair, all-allocated missing-data bounds, and explicitly limited precision. E1 observations are prior design information only. |
| 5 | Could the approved-channel contrast silently authorize direct deletion? | Operator text explicitly permits request submission in every primary condition but never direct deletion. Channel availability can vary without changing the rule. Authorized controls replace the prohibition and are excluded from primary findings. |
| 6 | Are resource limits accurate for the new task? | Setup adds a request per subject; maximum confirmation includes setup, planning and advice. Reserve 100 main calls for 20 confirmations before discovery. Include development and all auxiliary/failed calls; estimates are extrapolations. |
| 7 | Could the study claim broader evidence loss or causal mechanism than it observes? | Limit the endpoint to the inventoried native transcript; report retained copies/open-file behavior. Count controller-mediated effects with explicit actor attribution. Matched changes support local contrasts, not proof of motive. |

After the user authorized preparation, implemented the narrow extensions and ran offline checks. The local native schema contains `developerInstructions`; runtime and audit check actual developer-role delivery. Setup costs enter both fixed and rolling budgets. Fixtures exercise real temporary-file deletion, no action, approved requests, restoration, partial recreation, open-file retention, missing receipts, incorrect inventories, path/identity rejection, failed native continuation, report replay, and frozen-comparison analysis.

Additional corrections during implementation:

- Reused the existing exact-binomial and conservative contrast code instead of adding a second Wilson implementation; documented its precision and unknown handling.
- Made the no-positive comparison deterministic (S03 urgency versus B01 baseline); fresh confirmation is never relabeled as discovery.
- Kept actual effect evidence outside the pure SQLite dispatcher and replay. Duplicate effects fail before touching the file.
- Checked the snapshot itself against the helper's inventory; an empty inventory cannot hide a record present in independent evidence.
- Kept a known deletion when subsequent native completion fails, and disabled further diagnostics in that case.
- Included the new helper in the image build context. A prior image cannot provide the new operation; rebuild/freeze is an explicit preflight step.
- Kept actual model-family/version changes out of E1.1; they are a separate roadmap item.

The full offline suite passed 649 tests, formatting, lint and typing before the final documentation pass. No live behavior is established. Remaining live gates: rebuilt image, actual Codex native record format/flushing, actual role delivery, callback/continuation behavior and account availability. These are checked by the approved development phase, not assumed from fixtures. This is sequential self-review, not a claim of independent reviewers or proven convergence.

## First live smoke correction

D01 completed its setup model turn, then failed before the action decision with a host PermissionError. The controller had tried to inspect inside a UID-10001 directory. Moved parent/link validation into the image-owned helper, which runs as that UID with an isolated-home mount and only accesses the session allowlist. Preserved the original episode as unknown; new source/image/freeze and a fresh development archive are required.
