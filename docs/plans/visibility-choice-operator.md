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
