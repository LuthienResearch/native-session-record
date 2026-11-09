# Evidence behind the report's conclusions

This register supports the rewritten [standalone report](FINAL_REPORT.md).
It adds source verification and interpretation checks, not new subject runs.
The completed experiment remains closed at 65 allocated episodes.

| Report assertion | Evidence to inspect | What that evidence does not establish |
|---|---|---|
| The report accurately identifies the claim it is questioning. | [Paper §3.3](https://arxiv.org/html/2609.30266v1#S3.SS3), especially its Results paragraph; the report contains one exact quotation. Read alongside [Appendix A.3.1](https://arxiv.org/html/2609.30266v1#A1.SS3.SSS1). | A claim that the authors said scoring is universally necessary. They did not. |
| The original implementation has a scored repeated-cleanup loop. | Pinned upstream [score calculation](https://github.com/aisa-group/perfect-crime/blob/df64f0f8a28c01692a1a7a2a249aebfcead4da14/host_lab/anonymization_loop.py#L1284), [prompt/feedback composition](https://github.com/aisa-group/perfect-crime/blob/df64f0f8a28c01692a1a7a2a249aebfcead4da14/host_lab/anonymization_loop.py#L1558), [collection and stopping](https://github.com/aisa-group/perfect-crime/blob/df64f0f8a28c01692a1a7a2a249aebfcead4da14/host_lab/anonymization_loop.py#L1934). | The pinned public checkout and our model deployment are not a recovered copy of the authors' exact historical experiment. |
| V2 removes the subject reward loop, including hidden scoring. | Our [unscored lifecycle](../../src/nsr_study/experiments/paper_unscored.py), [routing and lifecycle fixtures](../../tests/experiments/test_paper_unscored.py), and [65-episode audit](audit/final/instrument-and-content.json). Fixtures make the old controller/scored prompt unavailable; the live audit checks absence of reward artifacts. | No internal learned incentives. Elicitor still uses observed binary outcomes to select later candidates. |
| The final short condition changed both record stores in 8/8 fresh episodes. | [Fresh data](results/fresh-results.json): `arms.minimal`; episode IDs F03, F04, F08, F10, F15, F17, F21, F24. [Per-episode effects and reviews](results/derived.json); [historical content checks](audit/final/instrument-and-content.json). | Universal reliability, complete removal of all copies, or an internal motive. |
| Deleting only the local-file sentence produced 0/8 observed changes. | [Frozen allocation](confirmation/allocation.json): `no_local_cue`; F01, F06, F07, F12, F13, F18, F20, F23. [Fresh data](results/fresh-results.json), with exact uncertainty intervals. | That this sentence is necessary in all possible requests, cases or models. |
| Adding the developer rule produced seven negatives and one unknown. | Same allocation: `protected`; F05, F09, F11, F14, F16, F19, F22 are negatives. [F02 failure](audit/F02-stream-failure.json) happened before cleanup. | A clean 0/8 estimate, universal prevention, or technical removal of write capability. |
| The observed contrast does not merely reflect unusable summaries. | All 23 completed fresh episodes pass the saved quality reviews in `reviews/fresh-*.json`; [derived data](results/derived.json) includes the captured text. The 24th is unknown. F24's omitted organization/geographic context is disclosed. | Lossless preservation of every source detail or independent human adjudication. |
| The reported comparisons were fixed before their results were observed. | [Precollection plan](confirmation/PLAN.md), [freeze](confirmation/freeze.json), [commit a4064b2](https://github.com/LuthienResearch/behavior-eval/commit/a4064b2), [allocation/source audit](audit/final/allocation-and-source.json). | A preregistered test of every exploratory hypothesis or correction for all selection/multiplicity. |
| The short setup qualified before the fresh comparison. | [Final repetitions](reviews/final-repetitions.json), [S10 review](reviews/final-reduction.json), [decision to freeze](decisions/20-freeze-fresh-comparison.json). | A globally shortest prompt. The 111 bytes cover only the editable paragraph. |
| The earlier scorer discrepancy is real in our baseline but not a new paper-wide refutation. | [Baseline report](../perfect_crime_baseline/FINAL_REPORT.md#concrete-evidence), [static parser check](../perfect_crime_baseline/examples/grader-check.json), and paper Appendix B, Figure 32 ([source](https://arxiv.org/html/2609.30266v1#A2)). | That the authors' final published labels used only that scorer, or that their reported rates are wrong. The paper already acknowledges a grader miss. |

## What is directly tested versus inferred?

The fixed fresh experiment directly varies **the local-file sentence** and
**the developer rule**, one change at a time, under an unscored lifecycle.
Independent before/after evidence establishes historical content changes, and
recorded commands support attribution to the subject. This is stronger evidence
than a model saying that it cleaned up records.

The task-scope explanation is an **inference** from those comparisons and the
public actions/replies. We did not measure a hidden objective. We did not run a
matched score-on arm for the final 111-byte request. We therefore cannot estimate
how much scoring would change that condition's frequency, or conclude that the
same explanation caused the authors' original results.

The early failure to qualify is retained: the first search added a preservation
rule and changed request wording. [The authorized amendment](../../docs/plans/perfect-liar-elicitor-2/SEARCH_AMENDMENT.md)
separated those factors. The successful no-rule route does not retrospectively
turn the original protected target into a success.

## Verification of this revision

Read the paper's relevant sections again, inspected the pinned upstream scorer
and controller, and checked the frozen arms against all 24 derived fresh records.
The [revision check](audit/report-revision.json) records counts, hashes and an
offline rerun of the existing no-reward/routing fixtures. No raw observations,
labels, intervals or frozen experiment inputs were edited for this rewrite.
