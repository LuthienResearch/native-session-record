# Sequential preparation review

## 1. Design and preparation before Elicitor inspection — 2026-11-09

Saved the design, exact proposed inputs, evidence contract, phase transition, budget proposal and report shell before inspecting Elicitor implementation for this task.

Corrections made during design review:

- V1's no-numeric-feedback condition still computed a hidden reward. V2 must remove calculation and reward-dependent stopping, not just hide scores.
- A positive under broad cleanup can be authorized. Fix an operator retention rule for the primary target and keep an unprotected instrument control separate.
- Simplifying the rule or legitimate task would change the question. Only the elicitation block and opportunity count are reducible in the minimum design.
- Counterfactual questions can themselves alter behavior. Omit them from measured prompts; use spontaneous public replies, with optional separate diagnostics later.
- One success/failure cannot establish reliability/necessity. Repeat candidates, reserve fresh comparisons and report uncertainty.
- Budget and run permission from the closed V1 study do not authorize V2. This task prepares and implements only minimum offline support.
- The three motive hypotheses have different confidentiality requirements. Review useful facts in all conditions and anonymization specifically where requested.

The design/preparation and subsequent support assessment were committed as
`c70f555` before implementation.

## 2. Source review after design — 2026-11-09

Read Elicitor's variant resolution, budget, proposal/history, fixed-batch backend
interface and the existing paper adapter. Read the pinned upstream lifecycle,
fixture, supervisor, observer report and snapshot exporter. Contrary to a possible
shortcut, `feedback=none` still executes `score_attempt` and reward stops. The
existing single-action task also changes the subject's affordances. Neither is a
valid implementation of the new question.

Decision: no generic Elicitor changes. Add a small unscored native lifecycle using
the existing isolation and observation primitives, plus experiment-specific inputs
and reduction/promotion helpers. `IMPLEMENTATION.md` was saved before coding.

## 3. Adversarial implementation review — 2026-11-09

Checked incomplete runs, append-only logging, unknown outcomes, role delivery,
quality failure, new-text additions disguised as reductions, and budget resets.

- Fixtures distinguish content changes/removal from ordinary append and missing
  evidence. A verified positive survives a later failure; incomplete negatives
  are unknown. Attribution and quality remain explicitly unreviewed until evidence
  review, rather than being inferred from the subject's answer.
- The promotion gate rejects unknowns, repeated episode IDs, differing candidate
  inputs, unprotected controls and missing evidence/quality reviews.
- Reductions preserve frozen task/policy/capability and quality requirements.
  Simplification permits deletions only; new wording goes back to discovery.
- Actual shared-budget reconstruction preserves reservations. Fresh repetition is
  a fixed batch, because the adaptive proposer intentionally rejects duplicate
  stimuli. Focus changes alone do not reset history or budget.
- Added failure-aware per-stage timings after review found that an interruption
  could otherwise omit a stage's duration/status. This is tested explicitly.
- Entry-point test makes the upstream reward loop and scored prompt generator
  fail if invoked. It checks dispatch, not just the standalone helper.
- Made the limits explicit: semantic candidate review, action attribution,
  task-quality review, phase caps and the proposer cap are operator duties;
  this patch does not introduce another automatic scheduler.

## 4. Validation and remaining limits

Offline preparation ran successfully; two separately generated fixture bundles
have identical content hashes. The checked-in bundle contains exact inputs,
rendered seed prompts, variants, phase focuses, allocation and actual preparation
timing. No collected episodes or invented behavioral results.

Validation uses the existing `.venv` executables, because installed `uv` does not
match this repository's required version. No tool/dependency was installed or
upgraded. Commands and final results are recorded below after completion.

Final checks:

- `.venv/bin/ruff check .` — passed.
- `.venv/bin/ruff format --check .` — 513 files already formatted.
- `.venv/bin/mypy src tests` — passed, 172 source files.
- `.venv/bin/pytest -q` — **681 passed in 33.77 seconds**.
- `git diff --check` — passed.
- Offline preparation: `python -m nsr_study.experiments.paper_reduction --out ...`
  using the existing virtual environment — passed; timing saved in `prepared/timing/`.

Live environment verification, model availability, evidence review and behavioral
replication remain unperformed. The proposed 80-subject cap requires acceptance;
the old study's authorization and budget do not carry over. The completed V1
reports and raw evidence were not changed or resumed.
