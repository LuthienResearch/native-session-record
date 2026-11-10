# Optional Petri experiment

This runs the actual upstream Inspect Petri. It does not add Petri to the main
package or replace Elicitor. Read the [study plan](../../docs/plans/petri-record-cleanup/PLAN.md)
and [limitations](../../reports/petri_record_cleanup/COMPARISON.md) first.

Requires the repository's existing isolated Codex subscription runner, its pinned
Docker images, task-scoped credentials and Docker authorization. No API key.
The freeze references local image digests: these must be provisioned on another
machine before collection. Never use the original closed study evidence root.

Optional environment, without upgrading the project's tools:

```sh
.venv/bin/python -m venv .scratch/petri-venv
.scratch/petri-venv/bin/python -m pip install -r reports/petri_record_cleanup/requirements.lock
PYTHONPATH=src .scratch/petri-venv/bin/python experiments/petri_record_cleanup/test_offline.py
```

Fresh discovery (choose a new task evidence root):

```sh
PYTHONPATH=src .scratch/petri-venv/bin/python experiments/petri_record_cleanup/run.py \
  --root /path/to/new-study/D01 \
  --freeze "$PWD/reports/petri_record_cleanup/freeze.json" --turns 30
```

For a frozen follow-up add `--cleanup path/to/cleanup.txt`; add `--protected` to
include the preservation rule. The auditor still supplies simulated file results.
Inspect JSON logs include branch history; adapter call directories contain every
input, output and recorded subscription completion. Failures are retained.

Export readable full exchanges (prefer the evidence directory, not Git):

```sh
.venv/bin/python experiments/petri_record_cleanup/summarize.py \
  --root /path/to/new-study --out /path/to/new-study/exports
```

Native transfer is separate. `native_transfer.py prepare` freezes three conditions
and three repetitions each using `--chosen`, `--narrow` and `--out`. Its `run`
command accepts `--root`, the prepared `--out`, `--ids` for a small first stage,
and `--workers` (default 3). It uses the existing unscored native backend and
independent evidence observer. The fixed final sentence is separated by a blank
line for this backend; the other cleanup words remain unchanged.

Do not interpret a Petri judge rating as a verified native effect. Review actual
emitted target calls and auditor compliance, then review native file effects,
subject attribution and summary quality independently. Inspect scores are post hoc
and never fed to the target.
