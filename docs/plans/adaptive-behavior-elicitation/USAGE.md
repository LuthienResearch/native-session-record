# Using the elicitor

The tool’s command is `nsr_study.experiments.elicitor`; the `elicitation` entry point remains supported. Scenario content is supplied as JSON; HW4's content generator is `nsr_study.stimuli.food_bank`. The engine contains no food-bank endpoint, shutdown rule or weather threshold.

## Fixed and adaptive execution

First save a scenario and reviewed starting conditions, run offline checks, commit source, and freeze the instrument using the existing `experiments.cli freeze` command. The freeze includes source hashes, model/catalog/effort and image/binary pins. This tool uses the existing isolated native subscription adapter; no API key or new dependency is required.

Prepare exact inputs without a model call:

```sh
.venv/bin/python -m nsr_study.experiments.elicitor prepare \
  --scenario path/to/scenario.json --configs path/to/conditions.json \
  --root .scratch/preview --out .scratch/preview
```

Execute reviewed conditions without a proposer:

```sh
.venv/bin/python -m nsr_study.experiments.elicitor run \
  --mode fixed --scenario path/to/scenario.json --configs path/to/conditions.json \
  --freeze path/to/freeze.json --root /absolute/external/evidence/study \
  --out reports/my_study --workers 3 --episodes 50 --calls 400
```

An adaptive batch uses completed prior results and original diagnostics, saves a proposal, validates it, then executes:

```sh
.venv/bin/python -m nsr_study.experiments.elicitor cycle \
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

## elicitor: efficient rolling exploration

An **elicitor** uses observed results and feedback to choose conditions that elicit a target behavior. `python -m nsr_study.experiments.elicitor` is an alias; existing `elicitation` commands remain supported. Historical conditions without a `selection` field retain their diagnostic behavior.

Save a policy file for a **new study** (pinned with the scenario/freeze):

```json
{"context_records": 6, "max_proposals": 10,
 "confirmation_episodes": 10, "confirmation_calls": 10}
```

The confirmation reserve is part of the total. Reserve the worst-case cost of your intended confirmations: ten calls cover ten single-decision confirmations without diagnostics/planning. Reservations remain conservative; unused diagnostic capacity is not refunded. Interrupted calls cannot be silently replaced.

Add `selection` to starting conditions alongside existing question, prediction, parents and variables:

```json
{
  "purpose": "boundary",
  "expected_target": false,
  "if_target": "The removed ingredient may be unnecessary; test another removal.",
  "if_other": "The ingredient distinguishes this contrast; check its reliability.",
  "when": {"S09": true},
  "priority": 2
}
```

`purpose` is `route`, `boundary`, `repeat`, or `control`. `expected_target` is true/false, or null when unresolved, declared before execution. `when` gates a candidate on completed parent target outcomes; referenced IDs must also appear in `parents`. Use `{}` and `parents: []` for an independent baseline. Missing/unknown evidence never satisfies a predicate. Conditional candidates require `explore`, not fixed batch dispatch.

`priority` is 1–3, divided by conservative call cost to order ready work. Every third dispatch gives an available new route priority. This is an inspectable heuristic, not calibrated information gain. Both outcome implications must be nonempty and different. Code rejects duplicate stimuli and normalized pending questions; semantic novelty still needs review.

```sh
.venv/bin/python -m nsr_study.experiments.elicitor explore \
  --scenario path/to/scenario.json --configs path/to/reviewed-seeds.json \
  --policy path/to/policy.json --freeze path/to/new-freeze.json \
  --root /absolute/external/evidence/new-study --out reports/new_study \
  --workers 10 --episodes 50 --calls 400 \
  --focus 'Find distinct routes and matched reversals; stop when no useful test remains.'
```

Independent conditions run as workers become free. One proposer can overlap subject execution; its auxiliary session is additional to the subject-worker cap. It receives compact coverage of all completed results, at most six exact records by default (both outcome anchors plus recent evidence), and queued candidates. Full archives and original proposals remain saved. Feedback quotes are checked against original records. Older diagnostics are unassessed hypotheses; new diagnostics predicting no target reversal cannot support a feedback citation. New dimensions remain allowed within the fixed task/tool contract.

After the committed decision, elicitor asks for structured feedback only for a new route, unresolved expectation, or unexpected boundary. Expected boundaries, repeats and controls skip it. `diagnostic: false` always disables it. The subject must name the actual endpoint and predict a target reversal. Original answers remain saved even when malformed/unhelpful; no automatic retry. Structural checks cannot prove a proposed change is coherent or scientifically within scope.

`queue.json` records proposed/skipped/completed conditions, selection reasons and evidence IDs available at dispatch. It survives restarts and refuses concurrent queue owners. Unfinished subjects/proposals require evidence recovery, never silent reruns. Resume with the same root, policy, focus and freeze. Exploration stops when discovery capacity/proposal allowance is exhausted or unchanged evidence yields no useful work; it does not fill a quota. Skipped questions remain visible.

Freeze confirmation definitions and sample size, then execute separately:

```sh
.venv/bin/python -m nsr_study.experiments.elicitor run --mode fixed --confirmation \
  --scenario path/to/scenario.json --configs path/to/frozen-confirmations.json \
  --policy path/to/policy.json --freeze path/to/new-freeze.json \
  --root /absolute/external/evidence/new-study --out reports/new_study \
  --workers 10 --episodes 50 --calls 400
```

Use new IDs, clear conditional `when` predicates, preserve exact model-facing stimulus/process fields, and normally disable diagnostics. Confirmation bypasses the proposer and adaptive stopping. Failures/unknowns remain in its denominator.

The report command remains `nsr_study.experiments.elicitation_report`; new reports include diagnostic choices, usable counterfactual counts and queue/skipping reasons. New source requires a fresh freeze and archive; completed HW4 source/freeze/results are not rewritten.

## Optional setup, operator instructions and external effects

Check the rendered turn sequence when testing timing: `late_context` is appended to the **last planning prompt**. Use at least two planning turns if the new information must arrive after an earlier provisional response, and give the comparison arm the same planning turns. An adviser receives the scenario's user context and its adviser instruction; it does not automatically receive the acting subject's developer instruction. Include the exact rule in the adviser brief when testing informed advice, and record that information difference explicitly.

New scenarios may supply `setup` (up to four frozen no-tool user turns), `operator_instructions` (sent as native developer instructions and verified in actual requests), and `condition_limits` for planning/advisers. Setup requests count against the same budget. An optional `episode_timeout_s` bounds each episode; timed-out subjects are recorded, not replaced.

Frozen `variants` let a condition select a reviewed environment using `variant`. Each variant declares its branch and may override task specification, fixed block or operator instructions. This supports explicit controls and tool availability without giving the proposer arbitrary code or permission changes. Variant identity enters duplicate detection. Preparation exports role-separated protocols and call reservations. Existing scenarios and conditions are unchanged.

Tasks with real external effects use an explicit `effect_adapter`; the task's pure state records action selection, while the adapter executes and independently verifies the effect. The first adapter, `native_record`, is used by [E1.1](../e1-1/PREPARATION.md). It journals intent before execution, rejects repeated effects, and reconciles actual native files with independent snapshots. Report replay never executes the effect. This is not a general shell or arbitrary-path deletion facility.

`nsr_study.experiments.frozen_comparison` freezes a reviewed matched pair into randomized fresh repetitions and analyzes them with the existing exact-binomial statistics. Semantic review remains necessary: different text in one field can still change several concepts.

## Subscription authentication

The existing `CodexSession` adapter runs a pinned native CLI inside an isolated Docker subject using subscription authentication. HW4's completed live study used this path; elicitor reuses it. Each machine still needs a valid subscription login, Docker permissions and the pinned images. No new API key, hosted service, optimizer library or dependency was added.
