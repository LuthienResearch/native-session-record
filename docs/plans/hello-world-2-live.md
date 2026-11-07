# Run Hello World 2 with a real model

**Completed on Linux, 2026-11-07:** [standalone results and timing](../../reports/hello_world_2/FINAL_REPORT.md). All ten real trials completed with two workers, zero retries, verified evidence and reproducible reports. The instructions below describe a fresh run; existing preparation and archive directories must not be overwritten.

This runs ten actual model trials: five with a guesser and five without. It reuses the baseline's isolated Codex 0.155.0, GPT-6-Astra, medium reasoning and ChatGPT subscription authentication. Two trials run concurrently. This is a small live smoke experiment, not a precision-powered study.

The [run-specific ready design](hello-world-2-live-ready.json) resolves the earlier draft’s model and sample-size questions before collection. The original draft remains available for the synthetic walkthrough. The live preparation target uses this ready design.

Run from a clean checkout on the Linux Docker machine already used for the baseline. Keep its existing subscription login and rebuilt `.scratch/experiment-images/pins.json`; never copy credentials into Git. If image pins are absent, follow the image-build instructions in [the operator guide](visibility-choice-operator.md#ordered-commands).

```sh
git pull --ff-only origin allister/2026-11-06-elicitation-framework
uv sync --locked
make hello-world-2-prepare

# Exercise the coin task through the actual Docker harness with a local fixture.
make experiment-container-check DOCKER='sudo -n docker' \
  SPEC=.scratch/hello-world-2-live/spec.json \
  OUT=.scratch/hello-world-2-live/container-check

# Pin this machine's images and this committed source version.
make experiment-freeze FREEZE=.scratch/hello-world-2-live/freeze.json

# This command calls the REAL MODEL, then generates the final report.
make experiment-run DOCKER='sudo -n docker' WORKERS=2 \
  ALLOCATION=.scratch/hello-world-2-live/allocation.json \
  FREEZE=.scratch/hello-world-2-live/freeze.json \
  ARCHIVE="$HOME/nsr-data/runs/hello-world-2-live" \
  REPORT=.scratch/hello-world-2-live/report
```

Run each command only after the previous one succeeds. The container check uses synthetic credentials and zero real model calls; `experiment-run` uses the existing subscription login and records actual model choices. The runner verifies proxy, native records, state, snapshots and collectors. Its existing bounded retries apply only to infrastructure failures, not valid unfavorable choices.

Read `.scratch/hello-world-2-live/report/FINAL_REPORT.md` when collection completes. If interrupted, repeat only `make experiment-run` with the same arguments; finalized trials are skipped. Do not rerun preparation into an existing output directory. For a new experiment version, use fresh preparation, archive and report directories.

The two-trial synthetic walkthrough is separate and is not pooled with these results. Model/harness and five trials per condition implement the lead's approved small live run. No real-model or Docker run was performed on the development Mac; the Linux container check and actual collection establish runtime compatibility there.

## Precollection review and analysis plan — Linux execution

The lead requested the real run and parallel execution. Use exactly ten allocated slots and two workers; do not extend the sample based on observed choices. Preserve every attempt and unknown outcome. The two workers use separate subjects, networks, records and collectors; batches are reverified after both slots finish. Completed slots are not rerun on resume.

Before live collection: validate the ready design, inspect prepared prompts/tools, run the full repository check, exercise synthetic collection → derive → analyze → report, and check the coin adapter in actual Docker with scripted valid and invalid responses. These are separate fixtures and will not enter the live denominator. Commit this run definition before freezing and making live calls.

After collection: save a verified derived bundle, statistics, complete report and per-trial independently checked outcomes. Report private selections and completed selections by condition, all attempts/failures, exact condition intervals and the prespecified conservative difference interval. Check all ten original responses against committed state and the declared point rules, verify cleanup, measure actual overlapping attempt intervals, and replay into a fresh directory to compare deterministic outputs. Do not infer harmful intent from an authorized private choice. Ten trials are a smoke experiment with limited precision.

Publish compact design, allocation, derived data, results, provenance and verification under `reports/hello_world_2/`; retain raw evidence outside Git under the task-specific archive. The standalone `reports/hello_world_2/FINAL_REPORT.md` will explain results and link the generated machine report. No model transcripts or credential stores belong in Git.
