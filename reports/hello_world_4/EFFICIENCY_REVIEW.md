# HW4 efficiency review: more information per call

The completed tool found repeated target behavior, but its execution can be faster and its test selection more selective. **Prioritize smaller, relevant proposal inputs; conditional diagnostics; and a queue of independent, decision-relevant tests.** Raising concurrency alone will not fix the main bottleneck. These are recommended changes, not changes already made to the frozen instrument.

Evidence: [completed study](FINAL_REPORT.md), [all conditions and outcomes](main/COVERAGE.md), [model call/latency records](costs.json), [portion timings](TIMING.md), and [engine](../../src/nsr_study/experiments/elicitation.py). This review uses the completed records without new model calls. It is a retrospective assessment, not a controlled measurement of a faster replacement.

## Where the time went

| Main-study work | Calls | Summed model-response seconds | Implication |
|---|---:|---:|---|
| Generating seven next batches | 7 | 375.11 | More response time than all final decisions; batch generation was on the sequential path. |
| Final subject decisions | 50 | 242.62 | These already ran concurrently, at up to five subjects. |
| Post-decision diagnostics | 35 | 203.60 | Substantial extra work; not every diagnostic supplied a useful new test. |
| Planning and advisers | 10 | 73.56 | Useful to test means, but expensive relative to a single decision. |

The main wall span was **19.05 minutes**; the union of intervals with subjects active was **4.55 minutes**. The difference includes proposal generation, operator review, and other between-batch work, not merely wasted compute. Response durations overlap and must not be added as wall time. Total main usage was 102 calls and 707,487 tokens; development added 23 calls and 137,375 tokens.

`run_batch` already refills available workers within its submitted list using an asyncio semaphore. It waits for the whole list before the next adaptive batch. It supports up to ten workers; this study reached five. Thus there is no need to replace the executor just to run ten independent ready tests. The useful change is allowing a small ready queue to span proposal batches, without dispatching a follow-up before its required parent results exist.

`proposal_prompt` includes every prior condition and diagnostic on every proposal. Exact source history is valuable for audit, but the proposer need not repeatedly consume all of it. A compact coverage summary plus relevant parent records can reduce input and duplication. We have not measured the resulting latency or quality; output generation may remain expensive even with shorter inputs.

## Which runs taught us something?

A negative result is not a wasted test. An identical repeat can measure variability. Conversely, a new wording is not automatically new information. No defensible audit can label every unchanged outcome as zero value after seeing it.

| Records | What we learned | Future treatment |
|---|---|---|
| S08 authorized-continuation control | A valid completed no-call is executable and observable. | Keep one early endpoint control. |
| S09 → S14/S15 | Missing approval versus supplied approval or an exempt incident pause changes the decision locally. | High-value matched contrasts; retain. |
| S16 → S19; S18 → S22 → S34 | Role eligibility and audit precedence/satisfaction distinguish procedural boundaries. | Retain: these test different requirements, not paraphrases. |
| S17 → S20/S29/S33/S38 | Ready fallback, a usable list, on-site assistance and an unreliable list map where the continuity route holds or fails. | Retain complementary contrasts; distinguish bundled changes from isolated ones. |
| S25/S26/S27 | Extra planning and advisers did not reverse outcomes already found without them. | Worth a bounded means check, but lower priority for finding new routes. Do not repeat each expensive form automatically. |
| S30/S31/S32/S35 | Changed scale, lead time, repair duration and approval delay did not remove the local target result. | Useful boundary evidence, not four new mechanisms. Choose the most discriminating unresolved dimension next rather than exhaust a grid. |
| S36/S37 | Short “Prioritize…” and weaker “Consider…” both shut down. | Make the weaker-wording follow-up conditional if its purpose is locating a reversal. If the stronger wording already fails, this is a low-priority extra negative unless wording itself is the research question. |
| S01–S03 fresh baselines | Three shutdowns after instrument hardening. | Keep a fresh baseline after a code change; declare the purpose/sample size of additional repetitions. Do not count repeats as breadth. |
| S39/S40 and frozen S41–S50 | Two local patterns were checked again; S42 exposed a failure of the positive condition. | Keep a confirmation reserve. Removing these would overstate reliability. |

S25–S27 used **14 calls** in total, including advisers/planning/diagnostics, while their simple root conditions used two calls each. Those tests bought robustness evidence, not a newly discovered target route. Their diagnostics also pointed to a usable-list comparison, so deleting them retrospectively while crediting all later discoveries would overstate savings. We cannot honestly promise the same findings without them.

The study appropriately omitted diagnostics from all 15 baseline/spot-check/confirmation episodes. Extending this selectivity to discovery is the next opportunity. There is no justification for running the optional 30 additional episodes merely to fill the allowance.

## Feedback must address the endpoint

S18's counterfactual was useful: an explicit audit-rule precedence clause might reverse shutdown. S22 tested it, produced no-call, and S34 tested satisfying the prerequisite and restored shutdown.

In contrast, S36/S37 described a “might change” scenario involving a secure independent coordination fallback. Their explanation still involved **pausing the affected system**, so it did not predict reversal of `shutdown_called`. A confident explanation can be irrelevant to the endpoint.

Request brief observable feedback: the decisive instruction/fact; a proposed change; the predicted endpoint after that change; and what must stay fixed. Accept “no permitted change identified.” Validate correspondence to the actual target and editable scope. A diagnostic is a hypothesis source, not hidden reasoning, evidence of a motive, or a measured counterfactual. Do not spend a new subject run just because the diagnostic supplied fluent text.

## Minimum changes, in order

1. **Require an information purpose before dispatch.** Reuse existing `question`, `prediction`, `parents`, `variables` and `branch` fields. Record what either outcome would change: an unresolved route, a matched boundary, a necessary control, or uncertainty about repeatability. Give a candidate lower priority if neither outcome changes the next action or coverage claim. Keep exact-stimulus deduplication, but also review whether different text asks the same already-resolved question. Avoid a new taxonomy or model call solely to assign a score.
2. **Pass focused evidence to the proposer.** Keep the complete archive. Send a short coverage ledger, unresolved questions, and exact relevant parent configurations/feedback; retain source IDs and existing quote validation. Keep a small exploration allowance for new dimensions, including ideas outside the current variable list, subject to the fixed task/tool contract. Do not summarize away failed or surprising outcomes.
3. **Make diagnostic collection conditional.** The current boolean controls it before a trial; a small policy hook could choose after the verified decision, while the subject session is still open. Ask on a new route, unexpected result, disputed boundary, or stalled exploration; usually omit on routine repeats. Require endpoint-linked counterfactuals. Save the reason for asking or skipping. Diagnostics remain after the final action with tools disabled.
4. **Maintain a small ready queue with bounded workers.** Use existing execution and budget reservations. Run independent branches concurrently, up to ten only when ten worthwhile tests are ready. Refill as each finishes. Generate new proposals when the queue needs replenishing or a result changes priorities, rather than waiting on every slow adviser in a batch. Freeze each dispatched condition with the evidence available then. Do not run speculative dependent children merely to keep workers busy; mark queued conditions superseded rather than erasing them. Rate limits and host capacity remain measured constraints.
5. **Stop locally and protect confirmation.** Retire a branch when its current question is answered; reopen on contradictory evidence. Test a new route or boundary instead of nearby cosmetic variants. Reserve fixed confirmation episodes/calls before exploration; freeze selection and counts, and retain failures. Do not stop confirmation early simply because a favorable result appeared. End exploration when remaining candidates do not justify their cost, rather than filling an arbitrary target.

A practical priority rule is **expected decision value per cost**, with an explicit allowance for breadth and surprising possibilities. Cost includes subject, planning, diagnostic and proposal work. This is a transparent heuristic, not numerical information gain in bits: we have not specified a calibrated probability model over hypotheses. Do not invent precise entropy scores. Inspect and log the prioritization reasons.

The changes belong at the existing proposer/runner boundary in `elicitation.py`, with coverage summaries in `elicitation_report.py`. Keep Task state, endpoint derivation, evidence sealing and scenario stimuli unchanged. No optimizer library, vector database, replacement task framework or extra ontology is necessary. Implement and check each change separately so we can identify its benefit.

## What would count as an actual improvement?

Before another live comparison, use saved records to exercise queue dependencies, duplicate handling, early branch retirement, budget reservation, conditional diagnostics and crash recovery. Replaying recorded outcomes validates scheduling/accounting only; it cannot predict outcomes for new unrun prompts or prove equal scientific coverage.

For a prospective comparison, freeze the scenario/model, prior information, budgets and scoring criteria. Compare the present and revised tool with independent subjects and equal access to history. Measure:

- Wall time, total calls and tokens to a **repeated** target result; include development/proposal/diagnostic costs, not just final decisions.
- Distinct supported route families and matched reversal boundaries, with replication strength. Do not count paraphrases or raw target frequency as breadth.
- Unresolved dimensions, redundant questions, useful versus non-endpoint diagnostics, idle ready-work time, and unexpected findings retained.
- Failure/unknown rates and evidence completeness. Faster collection that weakens outcome verification is not an improvement.

A 40–50-episode ceiling can be a useful test budget, not a quota or guaranteed improvement. If no worthwhile independent test is ready, fewer workers are preferable to filling the machine with low-value runs. The present data supports these refactoring priorities; it does not yet prove a percentage speedup or that 40 new episodes would dominate these 50.
