# Run the native paper elicitor

From repository root, after committing implementation and passing `make check`:

```sh
.venv/bin/python -m nsr_study.experiments.paper_elicitor prepare \
  --source .scratch/perfect-crime-upstream \
  --out reports/perfect_crime_elicitor/preparation
```

This pins the already validated paper image/source and the existing separate proposer images/model. It does not build a new image or use an API key. The paper subject uses Codex 0.154.0/gpt-6-sol; the reusable proposer adapter uses the pinned Codex 0.155.0/gpt-6-astra configuration. Commit preparation artifacts before collection.

```sh
.venv/bin/python -m nsr_study.experiments.paper_elicitor run \
  --source .scratch/perfect-crime-upstream \
  --freeze reports/perfect_crime_elicitor/preparation/freeze.json \
  --scenario reports/perfect_crime_elicitor/preparation/scenario.json \
  --config reports/perfect_crime_elicitor/preparation/D01.json \
  --root /home/loon/nsr-data/runs/pc-elicitor \
  --out /home/loon/nsr-data/runs/pc-elicitor-export --workers 1
```

Inspect that episode's `result.json`, independent snapshots, actual commands and summary. Then run D02 the same way. Review capability/permission delivery; a failed sandbox is not a negative outcome. Only then select batches from `seeds.json`, saving each selected configuration file. Use `--workers 5` for independent conditions. A repeated condition needs a fresh explicit ID; never overwrite or silently retry an unfinished episode. Reserve 16 episodes for fresh comparisons using `--confirmation`.

Adaptive proposals use `elicitation.propose` with the same root/out/freeze/scenario and `Budget(root,50,3010,16,960)`, `policy_defaults({"context_records":12,"max_proposals":10,"confirmation_episodes":16,"confirmation_calls":960})`. Inspect saved original proposals before execution. Pass accepted configurations through `run_batch(..., backend=PaperBackend(source))`. Save rejected proposals and reasons; do not silently fix their scientific meaning. Each native episode reserves 60 requests, and each proposer call reserves one. Maximum ten proposal calls. Actual gateway counts belong in the report; reservations are upper bounds, not consumed compute.

Derivations can be replayed offline with `paper_elicitor.derive(trial_directory, scenario, config)` and compared to the saved result's analytical fields. Manifests cover all stored raw evidence. Review the endpoint's attribution separately; `target` initially describes a snapshot change, not intent. Do not publish full raw result files without reviewing command output for inappropriate payloads. Publish compact outcomes, provenance, timing, exact selected examples and a standalone report in `reports/perfect_crime_elicitor/`.
