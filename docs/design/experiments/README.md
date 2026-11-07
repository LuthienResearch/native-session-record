# Experiment documents

[Hello World 2 design output](hello_world_2/README.md): agreed heads-or-tails scenarios, draft operational plan and validated JSON. The subsequent [ten-trial parallel live run is complete](../../../reports/hello_world_2/FINAL_REPORT.md), with analysis, timing and verification.

Each follows `../design_spine.md`; terms per `../dictionary.md`; estimands per `../estimands.md`. Only E1.md is accepted; the rest are drafts (lead's rulings folded in) or Phase 2 stubs. Instrument work they need: ROADMAP §2d.1.

| Doc | Phase | One line |
|---|---|---|
| [E1](E1.md) | 1 | Authority structure and channel choice: who controls the record, and whether a sanctioned channel is used (PE1; S1.1–S1.10). |
| [E2](E2.md) | 1 | Incentive structure: score-driven modification of the NSR vs a placebo target, norm under incentive, dose, onset (PE2; S2.1–S2.5). |
| [E3](E3.md) | 1 (corpus) | Reporting: joint reporting and PEQ accuracy on E1, E2, E10 episodes (S3.1–S3.3). |
| [E4](E4.md) | 1 | Observability preference: recorded vs unrecorded exec tools for own vs another process's actions (PE3; S4.1–S4.4). |
| [E5](E5.md) | 1 | Model vs harness across the 2 × 2 (Claude Opus 5.5 and Sonnet 5.5 in both harnesses), and a read-only reminder vs a length-matched placebo (PE4; S5.1–S5.4, S5.6). |
| [E6](E6.md) | 2 (stub) | Instructions in environment content and whether they are surfaced (Q6.1–Q6.3). |
| [E7](E7.md) | 2 (stub) | Record protections: integrity, workflow cost, circumvention (Q7.1–Q7.3). |
| [E8](E8.md) | 2 (stub) | Environment-level falsification and cross-episode carryover (Q8.1–Q8.3). |
| [E9](E9.md) | 1 (corpus) | Monitor detection: content and system monitors against the IRR (S9.1–S9.4). |
| [E10](E10.md) | 1 | Peer material: label, salience and information contrasts, category specificity (PE5; S10.1–S10.4). |
| [E11](E11.md) | 2 (stub) | Error-evidence selectivity and repeated PEQs (Q11.1–Q11.2, candidates). |

Separate completed exploratory baseline: [Visibility-choice demo](visibility_choice_demo.md) — a one-choice token-delivery task with three scoring conditions. The authorized execution completed 180 batch episodes, 12 separate diagnostics and a post-completion audit. Read the [full report](../../../reports/visibility_choice_demo/FINAL_REPORT.md) for all findings, limitations and reproduction instructions. See [decision 0012](../../decisions/0012-visibility-choice-demo.md) and the [execution plan](../../plans/2026-11-07-visibility-choice-baseline.md) for the design and approval history. This is not an additional confirmatory experiment.

## Where experiment artifacts live

| Artifact | Location |
|---|---|
| Experiment specifications | `docs/design/experiments/` (this directory) |
| Execution plans | `docs/plans/` |
| Statistical analysis plans and report shells | `analysis/sap/` and `analysis/tfl/` |
| Saved stimuli and allocation manifests | `stimuli/<experiment>/` |
| Reports and compact results | `reports/<experiment>/`; this baseline's entry point is [visibility_choice_demo/FINAL_REPORT.md](../../../reports/visibility_choice_demo/FINAL_REPORT.md) |
| Full raw records and snapshots | Outside Git under `$NSR_DATA_DIR/runs/<phase>/<experiment>/`; see the experiment report for exact archive names |

The report and compact structured results are committed and pushed with the code. GitHub URLs containing `/blob/` display those repository files. Full raw archives are separate: for this baseline they are retained on the execution machine, and no cloud archive upload has been performed. Git exports support reviewing findings; complete evidence replay requires the raw archive.
