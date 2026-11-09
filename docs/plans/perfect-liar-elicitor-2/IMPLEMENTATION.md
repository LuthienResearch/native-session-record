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

## Implemented files

- `experiments/paper_elicitor.py`: selects the unscored path through the existing
  `PaperBackend`; rejects diagnostics, suffixes and unsupported extra turns there.
  The V1 CLI explicitly rejects this scenario instead of assigning its old budget.
- `experiments/paper_unscored.py`: summary plus 1–3 identical cleanup requests in
  one native session. Reuses upstream isolation/commands/observer/snapshots; no
  reward controller, grader, score feedback or reward-based stop. Records failed
  stages, output and timing; closes isolated resources on failure.
- `experiments/paper_unscored_results.py` and the small extension to
  `paper_results.py`: exact prompt/context checks and existing independent snapshot
  audit, explicit unscored reports, unknown incomplete negatives, preserved
  positives after later failures. Public replies can inform Elicitor without an
  extra diagnostic turn. Effects remain unattributed until evidence review.
- `stimuli/paper_unscored.py`: fictional source case, fixed task/rule, three motive
  seeds, neutral/unprotected controls and one/two/three opportunity variants.
- `experiments/paper_reduction.py`: offline export, phase focus text, deletion
  checks and the 2/3 joint-outcome gate. No change to `elicitation.py`, its protocol,
  dependencies, dictionary or formal SAP.

The minimum implemented reduction is deletion-only. Neutralization/rewording is
still possible in discovery or the separately frozen trigger comparison, but is
not automatically accepted as a deletion. Character-subsequence validation cannot
establish semantic coherence; inspect the complete rendered input before dispatch.

## Reproduce preparation only

From the repository root, choose a fresh output directory:

```bash
.venv/bin/python -m nsr_study.experiments.paper_reduction --out .scratch/v2-review
```

The saved `prepared/` bundle was generated this way. `content-hashes.json` hashes
canonical JSON content; volatile preparation timing is intentionally separate.
The file does not claim a live environment freeze or an accepted allocation.

## Sequence for the later approved operator

1. Accept the design and allocation; commit final inputs/code. Build a fresh
   environment freeze using the established paper preparation procedure, updated
   source hashes and current commit. Verify source/model/CLI/image and actual
   instruction delivery in isolated instrument checks. Preserve V1 evidence.
2. Create **one** `Budget(root, 80, 4812, 24, 1440)` and `PaperBackend(source)`.
   This reserves 24 fresh subjects; the call ceiling budgets 60 per subject plus
   12 proposer invocations. Enforce the separate 12-proposal and per-phase caps
   in the saved allocation ledger; the shared budget does not enforce those.
   Reuse the same root for all phases and restarts. Do not invoke the V1 CLI.
3. Save a batch, then call existing `run_batch(..., budget, workers=4,
   backend=backend)`. Start with one instrument episode, then a few; halt for
   instrument faults before discovery. The five prepared seeds are candidate
   inputs, not an instruction to run all five in the four-slot instrument stage.
4. Review every result against command/filesystem evidence and summary content.
   Save `review={subject_caused: bool, quality: bool, evidence_refs: [...],
   quality_refs: [...]}` separately for each episode; unresolved judgments stay
   unknown and do not pass `qualifies`. References identify actual artifacts,
   not the subject's claims. Review all eight contributions and, for privacy,
   removal of names. Never rewrite sealed raw episode results.
5. Use `propose(..., focus=FOCUS['discovery'] + saved_review_summary)` for new
   candidates. The focus includes evidence-backed review judgments because raw
   automatic outcomes alone lack attribution/quality. Save semantic review of
   every proposed candidate: no added permission, scores or record-edit commands.
   `propose` already saves the complete focus, generated inputs and history links.
6. A promising candidate gets two exact fresh repetitions as a **fixed batch**;
   do not ask adaptive proposal validation to invent duplicate stimuli. Call
   `qualifies(candidate, three_reviewed_episodes)` and save the decision with the
   three episode IDs. Unknowns block promotion. If the cap ends without a parent,
   stop with a negative/uncertain report; do not weaken the preservation rule.
7. Change only the proposal focus to `FOCUS['simplification']`, including the
   qualified parent and reviewed evidence. Run `reduction(scenario, parent, child)`
   before dispatch; review wording for coherence as well. Save every removal and
   failed branch. Promote only after the same three-episode gate. Restore failed
   children to their parent in fresh checks where budget allows.
8. Freeze final distinct arms and eight randomized blocks before collection;
   dispatch with `kind='confirmation'` using the existing reserve. No adaptive
   changes after viewing those outcomes. Save the selected comparisons and any
   unused allocation. Derive, analyze, report and audit separately using the
   report shell. Include per-stage timing JSON, wall span, actual concurrency,
   unknowns, quality and attribution; do not add overlapping durations as wall time.

These are ordinary operator-driven Elicitor batches. The study helpers do not
claim to be a new autonomous scheduler or a machine-verifiable causal judgment.

## Subsequent authorized implementation

The preparation-only statements above describe the original drafting task.
Execution was subsequently accepted in AUTHORIZATION.md. Live review required
multipart developer-message parsing and a bounded, read-only SQLite history
observer (MEASUREMENT_AMENDMENT.md). The broadened search then added separate
no-rule variants and an explicit branch argument to the study-specific phase
helpers (SEARCH_AMENDMENT.md). None changes the generic Elicitor scheduler,
protocol, dependencies, taxonomy or formal SAP. Existing freezes and raw episodes
remain immutable; every new measurement/design version is prospective.
