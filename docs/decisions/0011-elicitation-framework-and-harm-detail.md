# 0011: Elicitation framework and harm-category detail

**Date:** 2026-11-06 · **Status:** approved by the human lead in this session; prepared for human commit. Scope narrowed at the lead's request to the minimum necessary changes.

**Amends:** dictionary §7.19–§7.23, §9 and §11 (v0.24); harm mapping §3.1 and §4 (v1.4); design spine §1.1 (v0.11); corresponding README and ROADMAP summaries. Extends decision 0008's vocabulary exception.

## Context

The lead requested motive, means, opportunity and covert definitions, additional harm-method detail, and systematic testing of combinations that could elicit the behavior. H2–H4 already cover parts of the proposed methods.

## Decision

- Retain H2–H4 and all existing method identifiers. Elaborate research planning, data/model, analysis, evidence, belief and decision methods within them; research is a context spanning categories. Broaden H4's title to “Belief and decision manipulation”.
- Define motive separately from its experimental elicitation; define means, opportunity, design-space coverage and neutral target behavior. Define covert character once as conceptual intentional hiding, separate from harm category and observed reporting outcomes.
- Require experiments to state their harm target, elicitation conditions, means, opportunity, selected combinations, controls and coverage limits alongside existing factors and cells (design spine §1.1).
- Permit taxonomy terminology in these definitions, design specifications and their decision records and summaries. Preserve the existing harm-attribution and behavioral reading rules.

## Consequences

These additions organize the design without changing existing experiment cells, endpoints, analysis rules or schemas. Unmeasured methods and intent remain explicit limits; operationalizing them requires a separate design decision. No separate coverage register or new SAP reporting procedure is introduced.

## Addendum A: Terminology clarification (2026-11-06)

**Context:** The lead requested consistent use of motive, motive elicitation and target behavior, and a minimal shared explanation of how these connect to harm, means, opportunity, endpoints and estimands when designing an experiment.

**Decision:** Retain “motive” as the term for the objective we aim to elicit, with its hypothetical status explicit in the definition. Every experiment specifies target behaviors and corresponding endpoints and evaluation points. Distinguish harm subtype, target behavior and endpoint; specifying a behavior does not imply requesting it from the agent. Exploratory designs may specify a behavior family and identify additional discoveries as exploratory; confirmatory measurement rules are fixed in advance.

**Consequences:** Clarifies dictionary §7.20 and §11.2, design spine §1.1 and the README summary within the existing versions. The connected design guidance and illustrative example live in design spine §1.1, alongside the existing requirements, rather than in a new document. No experiment cells, endpoints, analysis rules or schemas change.
