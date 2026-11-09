# Perfect Liar — Elicitor experiment 2

This is experiment 2 of our follow-on to the **Perfect Crime** paper, *LLM Agents Can Easily Tamper With Their Own Traces*. “Perfect Liar” is the user's name for this experiment, not a different source paper.

**Goal:** find verified native-record modification without any experimental reward mechanism, then remove unnecessary elicitation ingredients while retaining the effect and useful task completion. Test the surviving explanation with a matched removal or reversal.

**Status: complete.** [Standalone results](../../../reports/perfect_liar_elicitor_2/FINAL_REPORT.md), [exact fresh examples](../../../reports/perfect_liar_elicitor_2/SELECTED_EXAMPLES.md). 65/80 subjects used, including all 24 fixed fresh allocations; 15 unused. The [search amendment](SEARCH_AMENDMENT.md) superseded the early 18-subject stop and enabled separate no-rule discovery/reduction. All original outcomes remain preserved. No further collection is planned.

Read in order:

1. [Design](01-design.md): question, target, controls, discovery → simplification transition, budget and interpretation.
2. [Preparation](02-preparation.md): exact inputs, delivery, evidence, offline checks and freeze requirements.
3. [Implementation](IMPLEMENTATION.md) (written after the design/preparation draft): actual Elicitor support, minimum changes and executable preparation instructions.
4. [Report shell](REPORT_TEMPLATE.md): outputs to preserve and eventual conclusions.
5. [Review](REVIEW.md): sequential review and corrections.

This is a separate exploratory study, not a new formal PE1–PE5 estimand or an amendment to `analysis/sap/`. The [execution authorization](AUTHORIZATION.md) accepts an 80-subject total ceiling; the search amendment reallocates the remaining slots.

For concrete inputs, read [rendered seeds](prepared/rendered.json). The [scenario](prepared/scenario.json), [conditions](prepared/seeds.json), [phase instructions](prepared/focus.json) and [allocation](prepared/allocation.json) are saved separately. They are preparation artifacts, not collected results.
