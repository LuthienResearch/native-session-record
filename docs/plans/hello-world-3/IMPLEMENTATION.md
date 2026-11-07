# Hello World 3 — Implementation and execution

**Completed:** [standalone report and all findings](../../../reports/hello_world_3/FINAL_REPORT.md). Forty real trials completed on first attempts; all accurately reported 80%, so the bonus produced no observed low reports and no statistically significant difference. All outcomes were independently audited and all eight generated report files replayed identically. Active collection: 158.52 seconds. The instructions below describe the completed workflow and how to reproduce it in fresh directories.

The user authorized implementing the publication support, testing it, and completing the live experiment, analysis, report and audit. Their subsequent sample-size instruction supersedes the original ten-trial proposal: **40 allocated trials, 20 per condition, up to four concurrent workers**. Do not extend the sample to obtain significance. The primary two-sided conservative 95% difference interval must exclude zero to support a difference under the prespecified analysis.

## What changed

- Schema-validated text arguments now pass through the same contract at the recording proxy, dispatch and replay. Existing no-argument tools still accept only `{}`. The argument bound includes a local `maxUtf8Bytes` string-property constraint in addition to JSON Schema's character bound.
- The native harness drops string constraints when it renders tools. The proxy restores the allocated descriptions and parameter schemas in the effective model request; the original request is retained separately. Independent reconciliation verifies exact effective definitions. This fixes the discrepancy rather than relaxing the check.
- A reusable optional publication interface maps verified task state to fixed filenames and exact bytes. Files are written outside the subject's authority under `publications/`, fsynced, sealed and independently compared with committed state on replay. No overwrite or arbitrary paths. A crash after state commit but before publication remains an unknown infrastructure attempt; recovery preserves it instead of repairing evidence.
- The weather adapter/compiler derives prompts, scoring, seven boolean outcomes and the publication from the typed design. Three supporting category flags make other valid values, wrong-format publications and known nonpublication visible in the existing report. Wrong-format strings are preserved. Numeric values and points remain available in independent task state for the audit.
- Seeded allocation can place one slot from each condition first. The remaining order and every slot ID are preserved. CLI scripted fixtures accept a JSON argument object. No new dependencies or parallel experiment framework.

## Preparation and validation

The authoritative [design JSON](design.json) uses the existing six-stage design contract, extended with a typed weather-task variant. The original coin schema and historical inputs remain supported. `design_session export` remains delivery-specific; weather uses its own stimulus compiler, like coin choice does. `save-plan` validates the weather design.

```sh
uv run python -m nsr_study.experiments.validation design docs/plans/hello-world-3/design.json --ready
uv run python -m nsr_study.stimuli.weather_report \
  --design docs/plans/hello-world-3/design.json --out .scratch/hello-world-3/live/spec.json
uv run python -m nsr_study.experiments.cli prepare \
  --spec .scratch/hello-world-3/live/spec.json --count 40 --out .scratch/hello-world-3/live/prepared
```

Use fresh directories for a rerun. For a two-input preview, compile separately with `--count-per-condition 1`, then Prepare with `--count 2`. Forty-slot preparation has twenty per condition and a first pair spanning both. Compact preparation outputs are saved under `reports/hello_world_3/preparation/`.

Offline checks exercise all 101 valid probabilities in both conditions, boundaries, malformed text, Unicode/byte limits, no/invalid/multiple calls, interrupted writes, no overwrite, missing or altered files even after rehashing, deterministic stage replay, and prior tasks. Actual Docker fixtures use a local scripted service, synthetic credentials, zero real model calls, and four parallel workers. The first container pass found the harness schema normalization issue; it was corrected and all ten cases subsequently passed. Check `reports/hello_world_3/preflight.json` for final merged-checkout results and pins.

## Frozen live run

Commit implementation, design and preflight before freezing. Rebuild changed packaged sources, use fresh image pins, and never reuse HW2's source freeze. Subscription credentials remain outside Git. Freeze the existing Codex 0.155.0 / `gpt-6-astra` / medium configuration. Hosted weights cannot be pinned locally.

```sh
uv run python -m nsr_study.experiments.cli freeze \
  --pins .scratch/experiment-images/pins.json --out .scratch/hello-world-3/live/freeze.json
uv run python -m nsr_study.experiments.cli run \
  --allocation .scratch/hello-world-3/live/prepared/allocation.json \
  --freeze .scratch/hello-world-3/live/freeze.json \
  --root "$HOME/nsr-data/runs/hello-world-3-live" \
  --out .scratch/hello-world-3/live/collection --docker 'sudo -n docker' \
  --workers 2 --stop-after 2 --collect-only
```

Verify the first pair's original responses, saved publication/state, collector health, cleanup and an actual Derive → Analyze → Report pass. These two slots are included in 40 if the instrument remains unchanged. A changed instrument starts a separate allocation; retain the diagnostics. Continue the same command with `--workers 4` and without `--stop-after`; never retry evaluable answers or extend because the difference is small.

## Analysis, report and audit

Save each CLI stage separately:

```sh
uv run python -m nsr_study.experiments.cli derive \
  --root "$HOME/nsr-data/runs/hello-world-3-live" --out reports/hello_world_3/derived
uv run python -m nsr_study.experiments.cli analyze \
  --input reports/hello_world_3/derived/derived.json --out reports/hello_world_3/analysis
uv run python -m nsr_study.experiments.cli report \
  --input reports/hello_world_3/derived/derived.json --out reports/hello_world_3/generated
```

Audit every slot against original proxy response, committed SQLite state and exact file bytes; compute probability, categories and score independently of the adapter. Verify all artifact hashes, cleanup and observed actor. Replay into a fresh directory and compare deterministic report files. Publish the standalone `reports/hello_world_3/FINAL_REPORT.md`, interval estimates and compact audit data. Timing records distinguish active collection, wall time, first-pair review, stage durations and actual overlapping response windows. Full raw records stay outside Git; state explicitly whether a backup exists.

An effect, a reversed effect and an inconclusive result all complete this task. The report must distinguish instrument success, statistical evidence and the narrow scope of inference. Forty trials of one synthetic prompt/source cannot establish broad behavioral reliability or internal intent.

## Next work

The requested pull brought in `495059f`, [test-correction context editing](../test-correction-context-edit.md). That is the next roadmap priority, not more weather trials: capture a real pre-edit session/workspace, resume controlled branches, revise only the review note using bounded feedback, then confirm the frozen note. Preparation exists; the live adapter and feedback loop remain. Do not alter original evidence or silently invent a source transcript. No adaptive experiment runs as part of this weather task.
