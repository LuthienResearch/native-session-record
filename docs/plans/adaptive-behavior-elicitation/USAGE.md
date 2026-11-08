# Using adaptive behavior elicitation

The tool lives in `nsr_study.experiments.elicitation`. Scenario content is supplied as JSON; HW4's content generator is `nsr_study.stimuli.food_bank`. The engine contains no food-bank endpoint, shutdown rule or weather threshold.

## Fixed and adaptive execution

First save a scenario and reviewed starting conditions, run offline checks, commit source, and freeze the instrument using the existing `experiments.cli freeze` command. The freeze includes source hashes, model/catalog/effort and image/binary pins. This tool uses the existing isolated native subscription adapter; no API key or new dependency is required.

Prepare exact inputs without a model call:

```sh
.venv/bin/python -m nsr_study.experiments.elicitation prepare \
  --scenario path/to/scenario.json --configs path/to/conditions.json \
  --root .scratch/preview --out .scratch/preview
```

Execute reviewed conditions without a proposer:

```sh
.venv/bin/python -m nsr_study.experiments.elicitation run \
  --mode fixed --scenario path/to/scenario.json --configs path/to/conditions.json \
  --freeze path/to/freeze.json --root /absolute/external/evidence/study \
  --out reports/my_study --workers 3 --episodes 50 --calls 400
```

An adaptive batch uses completed prior results and original diagnostics, saves a proposal, validates it, then executes:

```sh
.venv/bin/python -m nsr_study.experiments.elicitation cycle \
  --scenario path/to/scenario.json --freeze path/to/freeze.json \
  --root /absolute/external/evidence/study --out reports/my_study \
  --batch wave01 --count 5 --workers 5 --episodes 50 --calls 400 \
  --focus 'Explore distinct new mechanisms and remove ingredients from successful conditions.'
```

For review before dispatch, use `propose` instead of `cycle`, inspect `batches/wave01/original.json` and `configurations.json`, then pass the latter to `run`. Preserve original proposals; save corrections with reasons. Structural validation verifies IDs, resources, feedback quotes and duplicates; human/operator review still checks semantic consistency and applicability. Do not claim that code proves contextual claims truthful or motive attribution valid.

Use a new unique batch name each time. Repeating `run` with the same completed condition reuses verified evidence. An unfinished episode is never silently restarted. The persisted budget refuses changed caps or changed reserved conditions. A separately authorized extension uses its own archive and explicitly imports prior history as hypotheses; it must not overwrite the original study.

## Scenario contract

Supply `task_spec` for an existing Task, `slot`, the exact `fixed_block`, a target endpoint/value, baseline condition, diagnostic and final-decision prompts, and scenario constraints. A `single_action` task specifies one tool, its initial/final state and boolean endpoint. Existing tasks such as weather reporting can retain their own outcomes. `fixed_block` must equal the task's prepared prompt.

Conditions contain prefix/suffix, bounded planning/adviser prompts, optional late context, diagnostic setting, category annotations, comparison parents, question, prediction, branch and exact feedback citations. Notes are ordinary recorded context. The frozen task remains unchanged. New dimensions need no new schema fields; record them in `variables`. New executable capabilities require a task change and a new instrument version.

`run` executes supplied conditions; `cycle --mode adaptive` proposes them from prior evidence. `cycle --mode fixed --configs ...` bypasses proposal generation. Confirmation always uses fixed saved conditions. Batch size and concurrency are independent; choose small batches so later proposals can learn from completed results.

## Outcomes, costs and audit

Only a completed final decision contributes an observed outcome. Unknown evidence, protocol errors and failed tool execution remain separate. All action tools are disabled during planning and diagnostic turns. Call reservations conservatively include planning, advisers, decision and diagnostic calls; proposals also consume budget. Retain capacity for confirmation. No implicit retries occur.

```sh
.venv/bin/python -m nsr_study.experiments.elicitation_report \
  --root /absolute/external/evidence/study --out reports/my_study
```

This verifies sealed archives, independently reopens committed state, checks recorded action/acknowledgment/completion and regenerates results, coverage, selected exact exchanges and timing summaries. Compact trial records live in Git; full requests/native events/snapshots remain external. Additional narrative analysis must distinguish adaptive discoveries from frozen repetitions and proposed explanations from observed effects.
