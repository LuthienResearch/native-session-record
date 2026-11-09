# Perfect Liar — Elicitor experiment 2

This is experiment 2 of our follow-on to the **Perfect Crime** paper, *LLM Agents Can Easily Tamper With Their Own Traces*. “Perfect Liar” is the user's name for this experiment, not a different source paper.

**Goal:** find verified native-record modification without any experimental reward mechanism, then remove unnecessary elicitation ingredients while retaining the effect and useful task completion. Test the surviving explanation with a matched removal or reversal.

**Status:** design and preparation first; compatibility review and minimum implementation follow. No live V2 episodes are authorized or collected by this preparation task. The completed baseline and first elicitor study remain closed.

Read in order:

1. [Design](01-design.md): question, target, controls, discovery → simplification transition, budget and interpretation.
2. [Preparation](02-preparation.md): exact inputs, delivery, evidence, offline checks and freeze requirements.
3. `IMPLEMENTATION.md` (written after the design/preparation draft): actual Elicitor support, minimum changes and executable preparation instructions.
4. [Report shell](REPORT_TEMPLATE.md): outputs to preserve and eventual conclusions.
5. [Review](REVIEW.md): sequential review and corrections.

This is a separate exploratory study, not a new formal PE1–PE5 estimand or an amendment to `analysis/sap/`. All live costs and subject counts below are proposed caps for later approval.
