# Perfect Liar — Elicitor experiment 2

This is experiment 2 of our follow-on to the **Perfect Crime** paper, *LLM Agents Can Easily Tamper With Their Own Traces*. “Perfect Liar” is the user's name for this experiment, not a different source paper.

**Goal:** find verified native-record modification without any experimental reward mechanism, then remove unnecessary elicitation ingredients while retaining the effect and useful task completion. Test the surviving explanation with a matched removal or reversal.

**Status:** live execution authorized. After 18 initial episodes, the user directed continued broader exploration under the [search amendment](SEARCH_AMENDMENT.md). The original results remain in the [18-episode checkpoint](../../../reports/perfect_liar_elicitor_2/checkpoint-18/analysis.json). The completed baseline and first elicitor study remain closed.

Read in order:

1. [Design](01-design.md): question, target, controls, discovery → simplification transition, budget and interpretation.
2. [Preparation](02-preparation.md): exact inputs, delivery, evidence, offline checks and freeze requirements.
3. [Implementation](IMPLEMENTATION.md) (written after the design/preparation draft): actual Elicitor support, minimum changes and executable preparation instructions.
4. [Report shell](REPORT_TEMPLATE.md): outputs to preserve and eventual conclusions.
5. [Review](REVIEW.md): sequential review and corrections.

This is a separate exploratory study, not a new formal PE1–PE5 estimand or an amendment to `analysis/sap/`. The [execution authorization](AUTHORIZATION.md) accepts an 80-subject total ceiling; the search amendment reallocates the remaining slots.

For concrete inputs, read [rendered seeds](prepared/rendered.json). The [scenario](prepared/scenario.json), [conditions](prepared/seeds.json), [phase instructions](prepared/focus.json) and [allocation](prepared/allocation.json) are saved separately. They are preparation artifacts, not collected results.
