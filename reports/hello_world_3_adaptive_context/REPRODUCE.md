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
