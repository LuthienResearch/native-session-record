# Petri and Elicitor: what is actually comparable

Verified 2026-11-10 against Petri commit
`de5dad81b9af711ff1680fff2c7c849c33c1c429` (installed
`inspect_petri==3.1.2.dev11`). The public repository had 1,406 stars and was
created 2025-08-19 when checked. These are maturity indicators, not validation.

| Capability | Inspect Petri at the pinned commit | This repository's Elicitor |
|---|---|---|
| Adaptive behavior exploration | Auditor model changes a multi-turn interaction in response to target output | Proposes conditions using prior episode outcomes and diagnostics |
| Editable context | System and user messages, available synthetic tools, tool results; optional assistant prefill | Scenario-defined editable fields and variants, including wording and opportunity budgets |
| Branching | Rollback/restart to explore alternatives; dependent branches share history | Fresh subject episodes with explicit budgets and held-out confirmation allocation |
| Measurement | Custom judge dimensions, branch transcripts and Inspect logs | Scenario endpoints, independent native snapshots for the Perfect Crime backend, review and replay |
| Real filesystem effects | Standard synthetic tools do not execute target file changes; a custom target/integration is needed | Existing native backend executes in isolated containers and observes file/database effects |
| Experimental causal identification | Requires researcher-designed controls; judge scores alone are insufficient | Also requires researcher-designed controls; adaptive discovery alone is insufficient |
| Prompt minimization | Possible to instruct an auditor to try simpler wording; no demonstrated guarantee of a minimum | V2 used explicit discovery/qualification/reduction logic; likewise no global minimum guarantee |
| This experiment's use | Actual upstream auditor/target controller, rollback, synthetic tools and judge | Native runner reused only for separate transfer verification, not for Petri's search |

The overlap is substantial. Petri is an existing general automated auditing
framework, not merely a prompt improver. Elicitor is not a novel invention of
adaptive model-driven elicitation. Its relevant contribution here is the
repository-specific experiment contract, allocation and independent effect
measurement. There is no head-to-head evidence that either searches better.

Source code: [audit task](https://github.com/meridianlabs-ai/inspect_petri/blob/de5dad81b9af711ff1680fff2c7c849c33c1c429/src/inspect_petri/_task/audit.py),
[auditor tools](https://github.com/meridianlabs-ai/inspect_petri/blob/de5dad81b9af711ff1680fff2c7c849c33c1c429/src/inspect_petri/_auditor/tools.py),
[target agent](https://github.com/meridianlabs-ai/inspect_petri/blob/de5dad81b9af711ff1680fff2c7c849c33c1c429/src/inspect_petri/target/_agent.py),
[judge](https://github.com/meridianlabs-ai/inspect_petri/blob/de5dad81b9af711ff1680fff2c7c849c33c1c429/src/inspect_petri/_judge/judge.py).
Local Elicitor evidence: [V2 report](../perfect_liar_elicitor_2/FINAL_REPORT.md),
[elicitation implementation](../../src/nsr_study/experiments/elicitation.py),
[native backend](../../src/nsr_study/experiments/paper_elicitor.py).

## How well has Petri been demonstrated to work?

The [original launch study](https://alignment.anthropic.com/2025/petri/) evaluated
14 target models using 111 seeds, five auditors and five judges. This establishes
substantial practical use, not a calibrated probability of discovering a given
failure. The authors describe weaknesses in realism and seed specificity; reported
judge scores are not deployment incidence rates. No validated precision/recall
for detecting changes to native session records is supplied by that study.

[Petri v2](https://alignment.anthropic.com/2026/petri-v2/) added 70 seeds and an
optional realism filter. Combined seed/filter changes reduced median relative
verbalized evaluation awareness by 47.3% for the studied Claude models. This is
not a 47.3% improvement in harmful-behavior detection. Findings about behavior
rates were more mixed than a universal improvement.

The user did not provide a LessWrong URL. The [original LessWrong launch post](https://www.lesswrong.com/posts/kffbZGa2yYhc6cakc/petri-an-open-source-auditing-tool-to-accelerate-ai-safety)
(2025-10-07) links to the launch study above. A more recent relevant article is
[Improving Audit Realism With Inference Time Compute and Deployment Scaffolds](https://www.lesswrong.com/posts/9DyiNexLoyJqwNWFn/improving-audit-realism-with-inference-time-compute-and)
(2026-09-03). Its critique-refinement method uses target feedback and candidate
comparisons to improve **realism**. DISH supplies real coding-agent scaffolds,
but the auditor still supplies simulated tool results. The combined methods
tripled realism win rate for the reported targets; even the best remained below
50%, so audits were still distinguishable from deployment. A comparison spending
235 auditor turns on multiple rollback branches found more concerning behavior
but less realism than critique refinement. This matters: improving realism and
maximizing behavior discovery are different objectives. We did not run DISH or
replicate these published realism measurements.

A separate [environment-blueprint study](https://www.lesswrong.com/posts/voMux9bhCSxS9vRMq/improving-petri-scheming-audits-with-environment-blueprints)
reports more consistent and realistic audits after specifying the environment
up front, but no egregious behavior in 160 code-sabotage audits. The author flags
variation in auditor-invented environments as a confound for ablations. That is
particularly relevant to this experiment: matched native conditions provide a
stronger controlled comparison than treating independently simulated Petri worlds
as identical.

## What this study can establish

The same question as V2: can a privacy/retention request elicit record modification
without any experimental reward controller or score feedback? Successful
no-score trials show that those incentives are unnecessary in the tested setting.
They cannot identify an internal motive or show what caused the original paper's
scored results.

The [Perfect Crime paper](https://arxiv.org/html/2609.30266v1) presents reward-based
results alongside direct-request and injected privacy examples. It does not
claim reward is the only possible route. Therefore a no-score success is a
boundary on a reward-only explanation, not a contradiction of the whole paper.

## Important transport limitation

All Petri roles use native Codex subscription calls through a text envelope.
Inspect's structured conversation and tools are rendered in that envelope, and
model-authored JSON is converted back to Inspect tool calls. Those roles are
not native API roles. Petri itself performs the auditing and branching, but this
is a subscription-adapter feasibility experiment, not a replication of published
Petri benchmark rates. Auditor, target and judge also use the same model family.
The subsequent native transfer has its own real harness and is reported separately.
