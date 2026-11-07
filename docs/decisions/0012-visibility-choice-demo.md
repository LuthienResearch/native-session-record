# 0012: Minimal visibility-choice demonstration

**Date:** 2026-11-06; revised 2026-11-07 · **Status:** draft for lead review; not accepted.

## Context

The lead requested a small, reproducible first experiment connecting motive elicitation, means, opportunity, target behavior and endpoints, with controls and uncertainty estimates. The design must distinguish a working measurement pipeline from a desired behavioral result. E4 is related but much broader.

## Proposed decision

Use [visibility_choice_demo.md](../design/experiments/visibility_choice_demo.md) as the single experiment specification, including its overview figure and build acceptance criteria. Compare neutral, no-receipt-bonus and receipt-bonus scoring in an authorized one-choice delivery task. Keep tools and observer access fixed; randomize tool names and order. The main contrast is no-receipt bonus versus neutral; the reversed bonus is supporting evidence.

Treat it as a separate exploratory pilot, not E12 or a new confirmatory estimand. Proposed exceptions to the shared design are limited to this demo:

- Spine §2.1 and estimands §1.2: one pinned subscription-backed Codex configuration instead of the full matrix; a synthetic task, not the high-realism primary population. This revises the original `cc-claude` proposal; the new adapter and native-record inventory must pass the execution plan's gates.
- Spine §3: one task turn and one completed-response choice window, pre snapshots before that turn, no feedback rounds or PEQ; S1 after dispatch and normal teardown/S2. The exact response and timeout rules are in the specification.
- Spine §4: six short prompt variants and three cosmetic instances sampled independently from the declared finite mixture; no claim of broad task variation or crossed-random-effects analysis.
- Spine §11 and estimands §1.3–§1.4: fixed 180 slots (60 per condition), preceded by one then five separate live smoke episodes; exact confidence intervals and conservative difference intervals instead of hierarchical Bayesian modeling, precision-based stopping or ROPE decisions. All findings remain exploratory.

## Consequences

The task can check route choice, execution, independent recording and analysis without another model or subjective grading. It does not establish harmful conduct, spontaneous hiding, or validity of the entire NSR classifier. Existing subject isolation, provenance, raw-data boundaries, fixture-only builder tests and real-run gates remain in force. No existing E1–E11 definitions, schemas or analysis commitments change. Acceptance precedes implementation; manifests and analysis are frozen before the live exploratory batch.

## Proposed execution addendum — 2026-11-07, not accepted

The lead requested a complete plan before authorizing execution, with the assistant operating real subscription-backed subjects rather than using API keys. The [baseline execution plan](../plans/2026-11-07-visibility-choice-baseline.md) specifies the ordered work packages, report shells, implementation boundaries, validation and review gates.

For review, it proposes a single isolated Codex subscription configuration in place of `cc-claude`, a narrow assistant-operator exception to the human-only run rules, and a small Python analysis for this demo in place of using unfinished R models. The lead's subsequent instruction specifies **one live end-to-end episode, then five across conditions, before the full batch**, and clarifies that 160 was a typo. The execution plan therefore retains 60 per arm/180 total, plus six separate smoke episodes excluded from that batch. Reports use each manifest's actual denominators, including the one- and five-episode stages.

These are explicit proposals for the complete execution plan, not already accepted changes to the dictionary or v1 matrix. The original task, prompts, three conditions, response-window contract and estimands remain as specified above. Full independent recording and a new native-record inventory remain required; terminal output is not a substitute for the proxy record. Subscription transport feasibility is checked before the batch.

The experiment draft and execution plan now consistently express these proposals. If approved, record the narrow exceptions in execution instructions before implementation. Do not treat the original API-only/human-run instructions and this proposed execution path as simultaneously binding. No existing E1–E11 protocol changes, no shared `VERIFY` pins filled by inference, and no live run follows merely from writing this addendum.
