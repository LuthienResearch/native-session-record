# Reproduce HW4

The main collection is complete: 50 episodes, plus 10 separate development episodes. Reading or auditing it needs no new model calls. Use the [standalone report](FINAL_REPORT.md) and [selected exact decisions](SELECTED_EXAMPLES.md).

## Offline replay

From the repository root, with the preserved archive under `NSR_DATA_DIR` (default `/home/loon/nsr-data`):

```sh
.venv/bin/python -m nsr_study.experiments.elicitation_report \
  --root /home/loon/nsr-data/runs/hello-world-4-dev \
  --out reports/hello_world_4/development
.venv/bin/python -m nsr_study.experiments.elicitation_report \
  --root /home/loon/nsr-data/runs/hello-world-4-main \
  --out reports/hello_world_4/main
.venv/bin/python reports/hello_world_4/analyze.py
.venv/bin/python reports/hello_world_4/timing_report.py
.venv/bin/python reports/hello_world_4/build_report.py
```

Use relocated paths for the first two commands if needed. The analyzer uses `NSR_DATA_DIR` for both archives. Original window paths are retained as provenance; relocate archives without editing sealed originals. Original evidence replay on another machine requires the recorded archive layout or a path-mapping adaptation to the reader, not changes to raw evidence. No raw snapshots are needed to read the compact public results.

The analyzer checks the current main instrument against `preparation/freeze-main.json`; check out the frozen source commit `6597e23` for source files if later instrument changes have occurred, retaining the reporting scripts separately. Freeze contains source hashes, image/catalog/binary pins and model/effort. Development used `4ea0534` for live execution; its old source freeze is in each external episode archive. Main source did not change during collection.

The original native completion, tool callback/acknowledgment, dispatcher state, recorded requests/responses and all subject artifact hashes are checked. Summaries regenerated twice should match; new audit/timing files are deliberately different records of each replay, not experimental observations. Current hosted models may behave differently in a new live run even with the same model ID.

## A new live study

Follow the [generic tool guide](../../docs/plans/adaptive-behavior-elicitation/USAGE.md), using a new archive/output directory, fresh freeze and explicit budgets. Do not use the completed 50-slot archive to collect extra subjects. `run` reuses identical completed conditions and refuses changed ones; interrupted episodes need evidence recovery rather than silent retries.

This study called the generic `prepare`, `propose`, `run` and reporting commands. Proposal outputs received sequential operator review before `run`. `cycle` composes proposal and execution automatically with structural validation; semantic experiment review is still needed when new dimensions or changed assumptions are introduced. Every recorded wave focus, original proposal, corrected configuration where applicable and review is in `main/batches/` or `development/batches/`.

Frozen confirmation definitions and randomized IDs are in `main/batches/confirmation/`; independent continuity spot checks are in `main/batches/spot-check/`. Per-episode compact exchanges and visible diagnostics are under the stage's `trials/`. The saved `scenario.json` is the exact HW4 task; none of its content is hardcoded in the generic loop.
