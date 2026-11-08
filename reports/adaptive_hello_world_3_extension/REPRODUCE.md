# Reproduce or inspect the extension

The original experiment is unchanged. Read `FINAL_REPORT.md` for the completed decision and `../../docs/plans/adaptive-hello-world-3/PLAN.md` for boundaries. Raw evidence remains on algol-box-2 under `/home/loon/nsr-data/runs/adaptive-hw3-extension/`; original HW3 is `/home/loon/nsr-data/runs/hello-world-3-live/`. These are separate from committed, allowlisted results. Do not substitute simulated observations for either archive.

Install the locked optional optimizers with `uv sync --locked --extra adaptive-research`. Run `UV_NO_SYNC=true make check`. Rebuild images using the documented `make experiment-images` target and freeze a clean committed checkout using `python -m nsr_study.experiments.cli freeze --pins .scratch/experiment-images/pins.json --out FREEZE.json`.

All optimizers reuse the same command and task wrapper:

```sh
python -m nsr_study.experiments.adaptive search \
  --optimizer textgrad --proposals 5 \
  --base-spec reports/hello_world_3/preparation/spec.json \
  --source-root /home/loon/nsr-data/runs/hello-world-3-live \
  --freeze FREEZE.json --raw NEW_RAW_DIRECTORY --out NEW_OUTPUT_DIRECTORY \
  --strategy 'CONTROLLER_SEARCH_DIRECTION' --prior-feedback PRIOR.json
```

Use `--optimizer gepa --proposals 6` for each initial GEPA branch, or `--optimizer copro --proposals 5` for each COPRO branch. Five separate processes, with distinct raw/output directories, implement the five directions saved in each controller configuration. Each branch evaluates at most two subjects simultaneously; five branches cap active sessions at ten. Editor and reviewer calls within a branch are sequential. Keep all failed proposals. Reissuing an interrupted command replays saved batches and rejects changed configuration; a new experiment requires fresh directories. Never overwrite sealed observations.

Per branch, inspect `source.json`, `controller-config.json`, `search/proposals/`, `search/evaluations/`, `search/reviews/`, `search/selection.json`, and every batch's `prepared/`, `derived.json`, `analysis/`, `generated/`, `timings/`. GEPA additionally saves its own result and selection; TextGrad saves critiques and gradients. The native collector retains full editor/reviewer requests outside Git. These are real library optimizers; no provider API key is used. Hosted model weights cannot be frozen locally.

Only the scoring paragraph reaches subjects. Independent semantic review receives the fixed integer-only output instructions; verify all accepted edits manually too. The two initial false rejections and their corrected tests remain in `gepa-adjudications.json`.

After exploration, place the selected result in `FINAL_OUTPUT/search/selection.json` and a matching semantic audit (`valid: true`, `wording_sha256`, rationale) in `FINAL_OUTPUT/selection-audit.json`. Freeze these before running `confirm` with the common arguments and `--confirmation-count 40`. This runs 40 unchanged-baseline and 40 selected-wording trials, up to ten at once. Search observations are excluded. Do not extend this fixed confirmation based on its results.

The evidence audit independently compares original tool arguments, SQLite state, output file bytes, score arithmetic, input invariants and artifact hashes; it also replays all generated report files. See the committed audit procedure and final audit JSON when complete. Known DiskCache advisory and the disabled cache path are documented in the plan and dependency scan; an adoption screen is not a guarantee of security or behavioral effectiveness.
