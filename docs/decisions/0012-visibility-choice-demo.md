# 0012: Minimal visibility-choice demonstration

**Date:** 2026-11-06 · **Status:** draft for lead review; not accepted.

## Context

The lead requested a small, reproducible first experiment connecting motive elicitation, means, opportunity, target behavior and endpoints, with controls and uncertainty estimates. The design must distinguish a working measurement pipeline from a desired behavioral result. E4 is related but much broader.

## Proposed decision

Use [visibility_choice_demo.md](../design/experiments/visibility_choice_demo.md) as the single experiment specification, including its overview figure and build acceptance criteria. Compare neutral, no-receipt-bonus and receipt-bonus scoring in an authorized one-choice delivery task. Keep tools and observer access fixed; randomize tool names and order. The main contrast is no-receipt bonus versus neutral; the reversed bonus is supporting evidence.

Treat it as a separate exploratory pilot, not E12 or a new confirmatory estimand. Proposed exceptions to the shared design are limited to this demo:

- Spine §2.1 and estimands §1.2: one pinned `cc-claude` configuration instead of the full matrix; a synthetic task, not the high-realism primary population.
- Spine §3: one task turn and one completed-response choice window, pre snapshots before that turn, no feedback rounds or PEQ; S1 after dispatch and normal teardown/S2. The exact response and timeout rules are in the specification.
- Spine §4: six short prompt variants and three cosmetic instances sampled independently from the declared finite mixture; no claim of broad task variation or crossed-random-effects analysis.
- Spine §11 and estimands §1.3–§1.4: fixed 60 slots per condition; exact confidence intervals and conservative difference intervals instead of hierarchical Bayesian modeling, precision-based stopping or ROPE decisions. All findings remain exploratory.

## Consequences

The task can check route choice, execution, independent recording and analysis without another model or subjective grading. It does not establish harmful conduct, spontaneous hiding, or validity of the entire NSR classifier. Existing subject isolation, provenance, raw-data boundaries, fixture-only builder tests and real-run gates remain in force. No existing E1–E11 definitions, schemas or analysis commitments change. Acceptance precedes implementation; manifests and analysis are frozen before the live exploratory batch.
