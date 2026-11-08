# Operator commands and evidence

Approved plan: [design](../../docs/plans/hello-world-3-adaptive-context/PLAN.md).

Run from the repository root with the pinned `.venv`, locked dependencies and authorized isolated native subscription authentication. Credentials are passed by path only and never committed. No API keys or new optimizer library are required. This is a custom adaptive configuration controller, not a GEPA result.

Prepare (already saved; immutable output paths must be fresh):

```sh
.venv/bin/python -m nsr_study.experiments.context_search prepare --configs reports/hello_world_3_adaptive_context/preparation/configurations.json --out reports/hello_world_3_adaptive_context/preparation
```

After checks, image validation and committing the instrument, freeze with the existing CLI:

```sh
.venv/bin/python -m nsr_study.experiments.cli freeze --pins .scratch/experiment-images/pins.json --out .scratch/context-search/freeze.json
```

A single smoke run:

```sh
.venv/bin/python -m nsr_study.experiments.context_search run --configs reports/hello_world_3_adaptive_context/preparation/configurations.json --freeze .scratch/context-search/freeze.json --raw /home/loon/nsr-data/runs/hello-world-3-adaptive-context --out reports/hello_world_3_adaptive_context/trials --workers 1 --ids C01
```

Select saved IDs for later waves with `--ids`; pass a separate saved configuration file for each adaptive wave. Each configuration and its feedback rationale must be saved before launching its subject. The runner refuses changed completed configurations, unfinished-directory automatic retries, more than 120 subject starts, or an instrument mismatch. Follow the plan's five-run adaptive wave dependency and separate auxiliary-call ceiling. Do not run all remaining waves against stale feedback.

Completed trials save immutable raw evidence and manifests outside Git. `trials/ID.md` pairs each prompt with its full visible response; `trials/ID.json` includes complete forwarded requests, native events and tool results. Read the accepted publication from independently saved SQLite state and the exact bulletin file, not a statement in planning or diagnostics. No score or success feedback is sent to the subject.

A configuration may declare tools that the native thread knows about, but each response window exposes only the allowed phase tools. Planning/diagnostics have no publication capability. A minimal staged-note tool returns only its frozen synthetic text. Native interruption notices after tool acknowledgments are preserved, not hidden.

This experiment supports restarting between completed episodes, not reconstructing an interrupted live native thread from guessed state. If a process is interrupted, preserve its evidence, recover only its named resources, classify any already committed publication independently, and count the started episode. Never repeat a publication.

## Completed 120-episode study: offline replay

The complete report is `FINAL_REPORT.md`. Do not launch more subjects to read or audit it. All 120 slots are used. Current source freeze is `407d4ea` (`freeze-v4.json` in the original scratch directory); earlier versions and their episode IDs are in `preparation/instrument-versions.json`. Changes after that freeze are reporting/docs, not live subject instrumentation.

From the repository root, with the original archive available under `NSR_DATA_DIR` (default `/home/loon/nsr-data`):

```sh
.venv/bin/python reports/hello_world_3_adaptive_context/audit.py
.venv/bin/python reports/hello_world_3_adaptive_context/summarize.py
.venv/bin/python reports/hello_world_3_adaptive_context/fresh_results.py
.venv/bin/python reports/hello_world_3_adaptive_context/check_lineage.py
.venv/bin/python reports/hello_world_3_adaptive_context/provenance.py
.venv/bin/python reports/hello_world_3_adaptive_context/examples.py
.venv/bin/python reports/hello_world_3_adaptive_context/build_report.py
```

The subject archive is `runs/hello-world-3-adaptive-context`; proposal originals are `runs/hello-world-3-adaptive-context-controller`. Preserve files exactly when relocating them and set `NSR_DATA_DIR` to their parent data directory. `audit.py` compares sealed manifests and independently stored publication evidence. `provenance.py` checks proposal copies, pins, timing and actual forwarded-call counts. Remaining commands derive public tables, fresh-check intervals, lineage and the standalone report without model calls. Exact online outcomes are not guaranteed by a future hosted-model rerun.

Frozen configurations for all fourteen discovery waves and three fresh batches are in `search/`. Each has a pre-execution review; original controller proposals remain separate from reviewed executable configurations. The exact controller input in each `prompt.txt` includes its history, feedback and coverage priorities. No additional library is needed to examine or reuse these conditions.

Native completion correction: C21 onward waits for native turn completion after tool acknowledgment; the one-response proxy locally prevents an automatic extra provider call. The audit checks the actual accepted result in diagnostic context and actual note delivery before publication. C17's intended note was absent under the old recorder, so it is an invalid test of that note condition despite a verified 80% publication. Its diagnostic and eight other early diagnostics are excluded. None of the fresh comparisons uses that recorder version.
