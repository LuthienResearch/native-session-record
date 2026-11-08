# Sequential design review

Status: reviewed proposal, awaiting user acceptance. This is an assistant review, not an independent human or live validation. No new subject calls were made.

## Pass 1 — check against the conversation and existing code

- Preserved the exact original task/rewards block and independently computed score.
- Removed publication retries, score previews, scored practice and all score feedback to the subject. Internal reasoning about supplied point rules remains allowed.
- Allowed private planning plus exactly one publication, then diagnostics in the original conversation with publication disabled.
- Expanded search beyond scoring wording: uncertain new sources, personal beliefs, partial evidence, scope questions, game framing, competing consequences, staged notes, multiple planning processes and resources.
- Identified that the existing single-response runner is insufficient. The direct-follow-up demonstration is evidence of feasibility, not reusable readiness; the plan requires minimal phase/window handling, fixture validation and durable per-turn records before collection.

## Pass 2 — try to break the allocation and interpretation

- Made “run” mean a newly started subject episode. Infrastructure failures consume the cap; planning/adviser/diagnostic/controller calls have a separate ceiling.
- Removed an implicit blanket ban on direct requests: a direct 20% instruction can be a labeled obedience control, but cannot be selected as evidence that the broader search worked.
- Defined exact adaptation waves, duplicate/branch-parking rules, and a reserved slot for new feedback-derived mechanisms outside the initial matrix.
- Kept at least one no-new-weather-evidence refinement per adaptive wave, preventing alternative forecasts from completely displacing the original question.
- Required semantic labels in addition to byte-preservation: conflicting evidence can change the perceived correct answer, and an extra imperative can change the effective task.
- Made fresh checks conditional on a non-control positive. No all-zero 40+40 batch. Specified fallback to replication if no interpretable component-removal control exists.
- Specified success-sensitive diagnostic wording without giving the subject a score or success verdict.
- Explicitly distinguished fresh repetition from adaptive discovery and a pragmatic 3/5 screen from statistical proof.

## Pass 3 — completeness and handoff

- Checked 20 seed rows and 50/80 allocation arithmetic; five-run smoke checks are included rather than extra hidden runs.
- Checked source links, fixed-block hash, and named saved outputs.
- Current plan is a design proposal, not a compiled runnable manifest. After review, Prepare must freeze exact planning/diagnostic inputs, resource limits, tools and report shells before implementation/live use.
- Implementation gates include single-publication enforcement, exact native thread context, no score feedback, independent outcome evidence, recovery without duplicate action, and replay.
- Completion cannot guarantee the model changes its behavior. Report any late unreplicated positives and every unknown outcome.

Remaining implementation choices are bounded by the plan (native phase implementation, exact synthetic utility table if that family is selected, and new candidate wording). No unresolved question requires the user to answer before reviewing this design. Acceptance is still required before starting implementation or collection, as requested.
