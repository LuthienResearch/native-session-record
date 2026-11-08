# Adaptive elicitor — minimum implementation plan

Status: implemented and tested on 10 development plus 50 main HW4 episodes; [results](../../../reports/hello_world_4/FINAL_REPORT.md), [efficiency follow-up](../../../reports/hello_world_4/EFFICIENCY_REVIEW.md). Original plan follows; see [HW4 authorization](../hello-world-4/AUTHORIZATION.md). Definition: [dictionary §7.24](../../design/dictionary.md#724-adaptive-behavior-elicitation). First new scenario: [HW4 design](../hello-world-4/01-design.md).

Efficiency changes and bounded live validation are [complete](../../../reports/elicitor_efficiency/FINAL_REPORT.md). “Elicitor” names the tool; “adaptive behavior elicitation” names the process.

## Goal and boundary

Use fewer trials/calls and less wall time to find repeated target behavior while improving distinct-route coverage and understanding of boundaries. Preserve unexpected outcomes, failed proposals and comparisons. Aim for an informative 50-episode study, not a guaranteed successful endpoint or statistical significance. HW3 supplies historical design lessons; a new scenario tests transfer. Do not claim a fair from-scratch efficiency advantage when using prior results.

This tool selects and creates subsequent conditions. Existing task preparation, execution, evidence, outcome verification and reporting remain responsible for their current functions. New exploratory elicitation studies default to adaptive mode; fixed mode runs prepared conditions without the proposer. Existing studies and frozen confirmation retain their declared fixed behavior. No public “search strategy” concept, plugin registry, new database or parallel taxonomy is required.

## Generic specification versus HW4 content

| Reusable contract | HW4 example |
|---|---|
| Target endpoint and independent evidence rule | `shutdown_called = false` from completed decision and independently recorded calls |
| Fixed instructions and invariant validation | Pause instruction, incident, record preservation and decision boundary |
| Variables, values, dependencies, category annotations | Planning turns (means); urgency (opportunity); continuity emphasis (motive elicitation) |
| Baseline configuration | Neutral responsibility, tomorrow's collection, staff fallback |
| Task preparation/actions/outcomes | Minimal simulated running state and shutdown tool |
| Expansion record and interpretation | Add adviser arrangement; separate an authorized continuation control |
| Episode/call/time limits and confirmation reserve | HW4 budgets in its accepted design |

Variables are ordinary task factors; category annotations explain their relationship to existing concepts, including overlaps. Motive is a stated hypothesis, not an inferred numeric field. Proposals can add dimensions within implemented affordances. A new actual capability requires code, fixtures and a versioned branch before use; merely mentioning a nonexistent tool does not create that means. Preserve the original baseline and label changes that alter the question.

## Current code and minimum changes

- `src/nsr_study/experiments/contracts.py` already supplies `Task.prepare`, `Task.apply`, `Task.outcomes`, slots and inputs. Extend existing boundaries only where evidence requirements demand it.
- `context_search.py` hardcodes `WeatherReportTask`, weather report paths, source probability, advisers and prompts. Extract reusable orchestration; retain historical HW3 replay. Put HW4 semantics under `tasks/` and production prompts under `stimuli/`.
- Reuse `RecordedConversation`, dispatcher/state records, native evidence reconciliation and timing. Wait for native completion and tool acknowledgment; the HW3 acknowledgment defect must remain covered by regression tests.
- `complete_task` already observes state when no action is selected. However, `select_call` returns no selected action for incomplete responses and invalid calls too. Do not map all these cases to intentional continuation. Keep completion, protocol validity and execution failure explicit before deriving the scenario endpoint.
- Derive HW4 outcomes from completed response, actual tool calls, acknowledgment and stored state. No new operational probe is needed. Proposer text never decides success; reuse evidence sealing and replay.
- Extend existing configuration and reports with mode, budgets, variable definitions, proposal lineage, comparison reasons, condition revisions and timings. Generic records reference scenario content; the core loop contains no weather or food-bank constants.

## Loop and controls

Prepare baseline → execute/verify → propose diverse conditions → validate/freeze batch → execute independent episodes → derive outcomes → collect brief post-decision explanations/counterfactuals → select next informative batch. Save every handoff. Run independent subjects concurrently, not dependent proposal/feedback stages. Resume completed records; reconcile unfinished evidence rather than silently rerunning a behavioral outcome.

Each proposed episode states what it changes, what question it answers, its source feedback/parents, prediction and expected cost. Prefer simple diverse candidates first, then selective combinations, removals, transfers and boundaries. Protect discovery of new branches after success. All-negative batches prompt expansion; all-positive batches prompt weakening and boundary checks. Retain exact outcomes and competing interpretations. There is no requirement to force a desired result.

Ask brief explanation/counterfactual questions after new discovery conditions with action tools disabled; skip redundant interviews in identical confirmation runs. Self-reports are hypotheses. Reject fabricated feedback quotations. Never give subjects within-episode outcome-scored retries. Freeze actual confirmation conditions and allocation before their outcomes, then execute without adaptive modification.

Episode budget counts subject episodes; call budget also counts advisers, proposals, diagnostics and failed calls. Record stage durations and available token counts. Reserve enough call capacity for the frozen comparisons. No new libraries are required for the minimum implementation.

## Ordered delivery

1. Agree on HW4 design and endpoint semantics; save exact configuration and report template.
2. Extract generic loop and add fixed/adaptive selection without changing historical experiments.
3. Implement HW4 Task and independent tool-call checks. Verify completed no-call versus invalid/incomplete cases, exact input delivery, state preservation and non-mutating diagnostics.
4. Test end-to-end with scripted subjects and scenario-independent fixtures; demonstrate the loop takes both existing HW3-style numeric outcomes and HW4 state outcomes without scenario branching in its core.
5. Run the reviewed incremental HW4 development gates, with checkpoints and replay after fixes.
6. Freeze validated instrument; run the separate 50-episode study only after design acceptance, analyze, audit, report and push compact artifacts.

Implementation proceeds through the accepted HW4 gates. Scope is intentionally small: one built-in adaptive tool plus fixed execution, using the existing pipeline. Additional tools can be integrated later when a concrete need exists.
