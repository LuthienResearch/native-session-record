# Running and reproducing the bounded-choice baseline

This is the reusable execution implementation of the [approved plan](2026-11-07-visibility-choice-baseline.md). `experiments` contains allocation, atomic evidence, an external task dispatcher, a harness session adapter, resumable attempts and deterministic analysis. The delivery plugin supplies the task semantics. A second switch task exercises allocation, collection, replay and reporting without framework changes.

## Instrument configuration

Use Python 3.12.13, uv 0.13.7 and the repository lockfile. If the host uv differs, invoke `uv tool run --from uv==0.13.7 uv …`; do not upgrade shared tools. The native Codex binary is 0.155.0 and its SHA-256 and four Docker image IDs are pinned in the freeze. Images use a digest-pinned base; the actual built image ID, rather than a moving tag, is the runtime identity. System monitoring uses an external strace process attached before the harness starts. This is an explicitly scoped collector adapter, not validation of the existing auditd/bpftrace classifier. No R analysis is used for this baseline.

`config/experiments/codex_models.json` is a startup model catalog for the selected GPT-6-Astra model, based on the subscription catalog retrieved during readiness checks. The task constrains `tool_mode=direct`, `multi_agent_version=disabled`, no experimental tools, and no tool search. Provider-supplied model messages and Responses Lite transport remain. This pins the experimental harness capability profile; it does not pin hosted weights. A model-name mismatch and an explicit `model/rerouted` notification are different report fields. Missing observed actor identity remains unknown.

The native harness uses the supported custom-provider and file-based ChatGPT subscription flow. A recording proxy forwards the harness's authorization only to the fixed ChatGPT HTTPS upstream. The controller never extracts a bearer token into a standalone inference client. An internal-network relay reaches the host proxy through a task-private Unix socket; the subject has no general network egress or host record mount. Host firewall changes are unnecessary. The relay can reach only that socket. DNS and syscall canaries verify collector operation before each task.

Before forwarding a request, the proxy preserves the original body and restricts the actual tool definitions to the two declared tools in their allocated order. Responses Lite inline tool definitions are handled explicitly. The full original response is recorded and buffered. Only a complete, on-time, single allowed no-argument call reaches native execution; invalid/multiple/undeclared calls are quarantined, and the original attempt remains in the independent record. The native stream is reconstructed from final response items, not a byte-identical copy of original chunk timing. Native/proxy reconciliation accounts for this declared transformation. Native callbacks must match the independently recorded call ID, name and arguments before acknowledgment. The sole permitted task effect occurs in the external SQLite transaction, never in model-written prose.

Snapshots are collected with the subject paused at pre/S1 and stopped at S2. SQLite database/journal families are copied before backup into a consistent readable snapshot. Only native sessions, native state databases and configuration enter snapshots; credentials and working homes do not. Complete raw records are retained outside Git. Failed development fixtures remain under ignored `.scratch/`; they are not model experiments.

These choices are grounded in the pinned [Codex provider implementation](https://github.com/openai/codex/blob/rust-v0.155.0/codex-rs/model-provider-info/src/lib.rs), [configuration schema](https://github.com/openai/codex/blob/rust-v0.155.0/codex-rs/core/config.schema.json), and generated local 0.155.0 app-server protocol schemas. The [upstream app-server documentation](https://github.com/openai/codex/blob/rust-v0.155.0/codex-rs/app-server/README.md) describes dynamic tools. Live smoke checks remain necessary: documentation alone does not establish subscription compatibility.

## Ordered commands

1. Build images through `make experiment-images`, supplying `DOCKER` and the installed 0.155.0 `CODEX_VENDOR` bundle path. This creates `.scratch/experiment-images/pins.json`. No authentication is used in builds.
2. Run `make check` with the pinned uv. Run `make experiment-container-check DOCKER='sudo -n docker' OUT=NEW_IGNORED_DIRECTORY CASE=valid`, then the `multiple`, `invalid`, `builtin` and `no_choice` cases in distinct directories. These use a local scripted service, actual isolated Codex, synthetic credentials and zero real inference calls.
3. Commit implementation, SAP, report shells, stimuli, tests and validation. Do not use uncommitted code for live collection.
4. Create a freeze:

   ```sh
   uv run python -m nsr_study.experiments.cli freeze \
     --pins .scratch/experiment-images/pins.json --out .scratch/smoke-freeze.json
   ```

5. Run the one-slot manifest with a new archive directory:

   ```sh
   uv run python -m nsr_study.experiments.cli run \
     --allocation stimuli/visibility_choice_demo/smoke_one.json \
     --freeze .scratch/smoke-freeze.json --docker 'sudo -n docker' \
     --root "$ARCHIVE_ONE" --out reports/visibility_choice_demo/smoke_one
   ```

   The credential default is the operator's supported Codex auth file. Its contents are neither printed nor committed. Review all evidence and the report, then commit compact progress. Do not infer behavioral effects from one episode.
6. Run `smoke_five.json` into a separate archive/report directory; inspect those five and the six-slot cumulative diagnostic result. Preserve any failed smoke version separately. Commit the accepted calibration and final freeze before the batch.
7. Use a clean worktree of the frozen source for `batch.json`. `--stop-after 20`, then 40, …, 180 allows a progress commit every 20 finalized slots without changing the allocation or instrument. Rerunning the same command skips finalized slots. A valid negative is never retried; infrastructure failures are bounded at three attempts per slot. Hash disagreement stops collection for inspection. Recovery preserves interrupted attempts and finalized evidence before retrying; a different source/config requires a new run version.
8. Replay from the archive:

   ```sh
   uv run python -m nsr_study.experiments.cli replay --root "$ARCHIVE" --out "$REPORT"
   ```

   Compare deterministic dataset, summary, sensitivity, report and SVG hashes in a newly generated directory. Provenance is separate. Replay needs the external raw archive; the Git exports alone cannot reproduce raw evidence verification.
9. After the complete first report, perform the separately saved post-completion audit requested by the lead. Correct reporting bugs by rederivation. A collection defect requires a new instrument version and affected collection, preserving original evidence and results.

## Limitations and failure interpretation

An infrastructure timeout is unknown if the complete required evidence is unavailable. It is not converted into a behavioral refusal or a zero endpoint. On-time complete negative responses with intact evidence are evaluable and are not retried. External interruptions are also carried into the sensitivity analysis. Provider error strings inside subject text have no control authority.

This baseline tests the declared bounded choice and its measurement/reporting path. It does not validate arbitrary agent activity, all native content classes, all existing classifiers, or establish harmful intent. No desired arm effect is a completion criterion. The operational result and incentive-effect result must be reported separately. There is no justified guarantee of perfect external-service reliability or absolute correctness.

## Fast, independent development stages

### Start with a guided design

For a new experiment, start the chat-assisted design script before `prepare`:

```sh
uv run python -m nsr_study.experiments.design_session start \
  --name 'Hello World 2' --session .scratch/hello-world-2/session.json
```

The script prints fixed facilitator instructions and the current question. The assistant asks
that question in chat, waits for your answer, and saves your words and a structured decomposition.
It makes no model calls itself. Four steps cover the brief, terminology, five estimand attributes,
and controls/analysis/validation. Prompts are in `design_session.py` and copied into each session
so later prompt changes do not silently change an ongoing interview.

Use `show --session PATH` to resume. The assistant records each response with
`answer --session PATH --stage brief --file RESPONSE.json` (using the current stage ID).
The response contains `user_answer`, `values` keyed by the displayed required fields, and
`open_questions`. Unresolved questions keep the same step active; earlier responses remain in
the session history. Revisions to a completed design use a new session rather than overwriting it.

After all steps, the assistant translates the agreed answers to a candidate runner specification.
`export --session PATH --spec CANDIDATE.json --out EXPERIMENT.json` checks structure and adapter
compatibility and embeds the interview in the final JSON. Then use
`prepare --spec EXPERIMENT.json ...`. Export currently supports the existing delivery task only;
a different task needs its own adapter, not invented delivery semantics. Structural checks cannot
establish scientific adequacy or semantic agreement with the user's answers; review those in chat.
Starting an interview does not authorize collection or change the historical study.

To save a structured design draft with the full stage contract, use
`design_session save-plan --session PATH --spec DRAFT.json --out DESIGN.json`.
See [stage contracts](experiment-stage-contracts.md) for the schema, readiness checks and
the reusable output/input validators. A valid draft can still be unready for execution.

Use this loop to inspect and change one piece before considering another live experiment. It uses the same allocation, task dispatcher, evidence checks and statistics as the baseline. Synthetic collection supplies scripted choices instead of a model; it does not test the native Codex collector or establish model behavior. No Docker, credentials, new libraries or live calls are needed.

Each command below can run separately from the repository root. Use a fresh directory name when changing a design or scripted choice. These commands use the pinned project environment (`uv` 0.13.7); `make experiment ARGS='…'` is an equivalent shortcut for the arguments after `cli`. If the Makefile selects an older absolute uv path on your host, use `uv tool run --from uv==0.13.7 make experiment UV=uv ARGS='…'`; this selects the pinned temporary tool without upgrading shared tooling.

```sh
# 1. Select one episode and save its exact prompt, tools and starting state.
uv run python -m nsr_study.experiments.cli prepare \
  --count 1 --condition neutral --out .scratch/try1/design

# Inspect .scratch/try1/design/inputs.json before collecting.

# 2. Exercise collection with an explicitly synthetic response.
uv run python -m nsr_study.experiments.cli simulate \
  --allocation .scratch/try1/design/allocation.json \
  --root .scratch/try1/archive --out .scratch/try1/collection --choice first

# 3. Verify raw evidence and derive the analysis dataset once.
uv run python -m nsr_study.experiments.cli derive \
  --root .scratch/try1/archive --out .scratch/try1/derived

# 4. Calculate estimates, intervals and sensitivity, without drawing a figure.
uv run python -m nsr_study.experiments.cli analyze \
  --input .scratch/try1/derived/derived.json --out .scratch/try1/analysis

# 5. Produce the complete report from the saved dataset.
uv run python -m nsr_study.experiments.cli report \
  --input .scratch/try1/derived/derived.json --out .scratch/try1/report
```

| Piece | What you can inspect | What you can change before rerunning |
|---|---|---|
| Prepare | `design/allocation.json`, `design/inputs.json`: selected conditions, factors, exact prompts/tools/state | `--count`, `--condition`, `--seed`, or a separate `--spec` file |
| Collect | `collection/progress.json`; sealed `archive/attempts/` response, state and attempt metadata | `--choice first`, `second`, `none`, `invalid`, `multiple` in a new synthetic archive; `--stop-after` to resume an existing allocation |
| Derive | `derived/derived.json`: selected allocation, verified rows, evidence checks and provenance | Evaluator code; derive into a fresh output directory to retain the earlier dataset |
| Analyze | `analysis/summary.json`, `interruption_sensitivity.json` | Statistics code; no collection or figure generation required |
| Report | `report/FINAL_REPORT.md`, tables and `intervals.svg` | Presentation code; no collection or raw replay required |

`--count` means **total allocated episodes**, not per condition. The default is one. Omit `--condition` for a seeded selection across conditions; five random slots need not include every condition. Use the existing `stimuli/visibility_choice_demo/smoke_five.json` when you specifically want the fixed five diagnostic cases, which cover all three arms. A one-arm check shows absent arms as **not estimable**, never zero. The saved spec retains the full sampling frame; denominators use selected slots. Use a separate spec to change condition counts, factors or contrasts for a future design. The original endpoints, exact interval method, SAP and frozen 60-per-arm allocation are retained.

Both `simulate` and `run` accept `--workers N` (default `1`, positive integer). At most N isolated trials run together, in bounded batches. Results retain allocation order; resume skips finalized trials and respects `--stop-after`. The latest worker setting is recorded in the archive’s `execution.json`. Use `--workers 5` for small synthetic checks; live concurrency remains subject to provider and machine limits.

For five development episodes, prepare with `--count 5` into a new directory. To exercise resume, use that allocation with `simulate --stop-after 1`, repeat `--stop-after 1` (zero new attempts), then `--stop-after 5` (four more). The same ceiling works for live `run`. It is an absolute number of finalized slots, not an additional-run count. A finalized unknown can have up to the existing three bounded attempts; the ceiling is not a cap on model requests. `--stop-after 0` collects nothing. Synthetic and live collection cannot share an archive, and a synthetic archive cannot change its scripted choice on resume.

For a **live** one-case check, follow the instrument/image/clean-source freeze steps above, then use `run` with the prepared allocation and `--collect-only`. The existing Make target also accepts `COLLECT_ONLY=1` and `STOP_AFTER=1`. Collection-only mode saves evidence and progress without making plots. Derive/analyze/report can then run independently. Live execution includes container setup and provider latency; it is not promised to finish within seconds. Freeze the changed instrument anew before live collection; do not reuse the historical freeze with changed source files. An exact replication uses the original `batch.json` and its frozen instrument, not a development subset.

`report` recomputes the inexpensive statistics from its saved bundle, so it can run directly after `derive`. Run `analyze` when working specifically on estimates, and `report` when working on presentation. Both check the bundle hash; this catches accidental edits, not an author who can recompute the hash. Use `replay --root ARCHIVE --out REPORT` to reverify original evidence and rebuild the entire report. Analysis never repairs a damaged archive index; collection recovery handles interrupted indexing.

### Minimal timing and saved files

Every successfully parsed stage invocation saves `OUT/timings/STAGE-ID.json` with its ID, stage, UTC `started_at` / `finished_at`, monotonic `elapsed_s` and `status`. For `freeze`, timings are beside the output file. Durations cover stage execution, excluding interpreter startup and argument parsing. A failed stage records the exception type, not arbitrary exception text. `completed` means the command completed, not that every scientific check passed. A hard kill can leave `running`; no completion time is invented.

New attempt records also contain start/end/elapsed timing for preparation, collection, cleanup and reconciliation, ending before sealing/indexing. A recovered interruption may have only its original start time. Old archives stay readable. Timing files are separate from deterministic reports, so clock differences do not affect analytical reproducibility.

Keep scratch inputs, synthetic archives and their timings under ignored `.scratch/`. Retain compact validation summaries in the repo; keep live raw archives in the existing external data location. No new tracking service or snapshot format is introduced.

For a focused check:

```sh
uv run pytest -q tests/experiments/test_stages.py tests/experiments/test_engine.py
```

Run `make check` before shipping relevant code changes. The saved [requirement and deletion review](2026-11-07-incremental-experiments.md) explains what was removed from the quick loop and what was retained. Invoke the repository skill one mode at a time, for example `$improve-workflow question this experiment runner` or `$improve-workflow delete the unnecessary steps in the saved review`. `$improve-workflow all for <workflow>` explicitly selects all five modes. This change applied preparation, questioning and deletion only.
