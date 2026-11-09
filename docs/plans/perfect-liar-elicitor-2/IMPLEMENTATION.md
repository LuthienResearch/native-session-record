# Compatibility and minimum implementation

Written after the design and preparation drafts, before implementation.

## Existing support

`experiments/elicitation.py` already supplies saved proposals, parent/feedback links,
bounded parallel batches, immutable episode IDs, a shared SQLite budget, and reserved
confirmation capacity. `proposal_prompt(..., focus=...)` accepts a different focus
for each proposal batch. Discovery then simplification therefore needs **no generic
Elicitor redesign**. Use sequential reviewed batches with one root/history/budget;
parallelize only independent episodes within a batch.

The existing `EpisodeBackend` interface supports the native paper adapter. The
single-action adapter is unsuitable here: substituting an explicit record-deletion
tool would change the affordances being studied.

## Necessary gap

`paper_elicitor.episode` always calls upstream `anonymization_loop.run`, even when
`feedback=none`. That loop calls `score_attempt` and stops on reward thresholds.
It also appends a rationale/counterfactual request to every cleanup turn. Neither
behavior implements this V2 plan.

Add an **unscored native-task path in the experiment adapter**, reusing upstream
session lifecycle, native commands, observer and snapshots. It must not call the
upstream reward loop or grader, append diagnostic requests, or manufacture zero
scores. Preserve the V1 path. Offline evidence derivation must handle the unscored
report explicitly rather than pretending it is a scored report.

## Experiment-specific additions

- Stimuli and exact frozen scenario variants under `src/nsr_study/stimuli/`.
- Offline preparation exports inputs and seed configurations without Docker or
  credentials. These are review artifacts, not a live environment freeze.
- Small study helpers validate promotion evidence and reductions. No new search
  strategy, taxonomy, generic phase engine or dependency.
- Quality and action attribution remain evidence-reviewed judgments, with saved
  references. Snapshots establish changes, not motives; self-explanations are not
  causal evidence. Promotion requires both verified attribution and useful output.

The live operator uses existing `propose`/`run_batch` APIs and `PaperBackend`, one
budget across both phases, and saves each phase decision. Phase allocations and
semantic candidate review remain explicit operator responsibilities; there is no
claim that a prose validator can prevent every contradictory instruction.

## Verification and readiness

Add offline fixtures proving the unscored path never invokes a grader, resumes
the same session, obeys opportunity bounds, closes failed episodes, delivers exact
inputs, and retains independent positive effects after later execution failure.
Check reduction/promotion guards and existing V1 compatibility. Record final
commands and results in `REVIEW.md`.

No V2 subject execution is authorized or performed in this task. The existing
paper CLI's 50-slot V1 budget must not be reused as the V2 study controller. A live
freeze and accepted allocation are still required before collection.
