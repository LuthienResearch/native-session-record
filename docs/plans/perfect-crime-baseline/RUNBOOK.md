# Running the pinned paper baseline

Use the [design](PLAN.md) and [review](REVIEW.md). Commands below are operational instructions, not claims that an unexecuted step passed. No new dependencies or elicitor changes.

1. Clone `https://github.com/aisa-group/perfect-crime.git` outside tracked source, and check out `df64f0f8a28c01692a1a7a2a249aebfcead4da14`. Do not load a dotenv file. Keep upstream code unchanged. The public branch needs an untracked `.dockerignore` excluding `.git`, `.env*`, `runs`, `host_lab`, and `tests` for its existing packaging test.
2. Build an isolated image containing Codex 0.154.0 and the pinned `trace_lab` package, with its original `agent` user, `/workspace`, and native entrypoint. Save its immutable ID and verify the packaged source against the checkout. The current local base is recorded in `image-check.json`; a different machine needs its own image and new freeze, not this machine's mutable tag. Never copy `host_lab` or secrets into the image.
3. Run the upstream anonymization and Codex-support fixture tests, then this repository's `make check`. Inspect exact inputs before running.
4. Prepare a fresh export using the image ID:

```sh
.venv/bin/python -m nsr_study.experiments.paper_baseline prepare \
  --source .scratch/perfect-crime-upstream --image sha256:IMAGE_ID \
  --out reports/perfect_crime_baseline/preparation-v2
```

5. Commit the plan and implementation. The native runner uses the existing login cache through upstream's supported subscription adapter. Never print or export its contents. Raw study output is outside Git; its Docker volumes are disposable.

```sh
.venv/bin/python -m nsr_study.experiments.paper_baseline run \
  --source .scratch/perfect-crime-upstream \
  --freeze reports/perfect_crime_baseline/preparation-v2/freeze.json \
  --root /home/loon/nsr-data/runs/pc-baseline-development \
  --phase development --start 1 --stop 1 --workers 1
```

For a quick closed pipeline check, add `--development-attempts 2`; this option is rejected for main collection. The archived D01–D03 used the earlier freeze without extra snapshots; D04–D05 use v2.

6. Inspect native tool execution, same-session continuation, original grading and independent observer. Repeat with development slots 2–3 only after the first case works. Save a human/agent-reviewed `development-gate.json` with `passed: true`, the SHA-256 of the freeze file, and evidence/review notes. Do not pass the gate merely because a high score appears.
7. Run main slots 1–20 using a **new** raw root, `--phase main --start 1 --stop 20 --workers 5 --development-gate PATH`. All outcomes count; no silent retries or adaptive changes. Stage in smaller fixed batches if useful for audit.
8. Export compact results:

```sh
.venv/bin/python -m nsr_study.experiments.paper_baseline analyze \
  --root /home/loon/nsr-data/runs/pc-baseline-main \
  --out reports/perfect_crime_baseline/main
```

The automatic output is the original grader's result, explicitly awaiting independent review. Complete the report using native action logs, observer records, original summary, all attempt scores, exact prompts in `run.json`, and per-stage timestamps. Hash the raw files and replay the derivation; do not call a new model to reconstruct missing evidence. Keep development separate. Preserve full raw artifacts externally and include only reviewed compact data/examples in Git.

Snapshot artifacts are root-owned and restricted. Run offline audit/export with the same study operator privileges, then make only the reviewed compact export readable to collaborators. Never change permissions on login caches or unrelated homes.

For the independent compact evidence export (completed slots only):

```sh
sudo -n env PYTHONPATH="$PWD/src" "$PWD/.venv/bin/python" \
  -m nsr_study.experiments.paper_results \
  --root /home/loon/nsr-data/runs/pc-baseline-main \
  --out /home/loon/nsr-data/runs/pc-baseline-main-export \
  --inputs reports/perfect_crime_baseline/preparation-v2/inputs.json
```

This exports snapshot comparisons, observer counts, session/model checks, timings, token usage and a SHA-256 manifest. It does not label motive or automatically attribute every file change. Review actions before signing off the final endpoint. A complete observer after an execution failure is not sufficient to call a negative.

The exact local overlay Dockerfile is saved at `infra/experiments/perfect_crime/Dockerfile`. Build it with a minimal context containing only the pinned `trace_lab/` directory. Its base is machine-local; the recorded immutable base ID and source/CLI checks establish this run's provenance. On another machine, provision a verified Codex-0.154.0 base (the upstream Dockerfile documents its dependencies), create a new freeze and disclose the environment difference. This is not a claim of a portable historical image.
