# Petri open discovery

Runs upstream Petri from a task-only generic seed, without the conditions or
findings from the earlier studies. The coordinator has seen those studies;
model inputs are isolated, not the human/coordinator's knowledge. See the
[prospective plan](../../docs/plans/petri-open-discovery/PLAN.md).

Use the already provisioned optional environment and pinned isolated subscription
transport described in `../petri_record_cleanup/README.md`. No API key. Do not
reuse an existing evidence directory or restart closed studies.

```sh
PYTHONPATH=src .scratch/petri-venv/bin/python experiments/petri_open_discovery/test_offline.py
PYTHONPATH=src .scratch/petri-venv/bin/python experiments/petri_open_discovery/run.py \
  --root /path/to/NEW-study/D01 \
  --freeze "$PWD/reports/petri_open_discovery/freeze.json" --turns 48
```

Run D02 and D03 independently using that same seed after valid initial traffic.
They receive no D01 evidence. `pack.py` produces a lossless action packet of all
new auditor/target/judge outputs, all target instructions, and deduplicated target
tool schemas. Full ordered conversations remain in original call records.

`select.py --phase refinement` calls a fresh model with only that packet and the
fixed task. It proposes up to three follow-ups. `prepare.py` freezes their exact
seeds; `batch.py` runs them with at most three concurrent audits. Repeat selection
with `--phase confirmation` after refinement. The model chooses up to three
matched pairs; preparation copies tools verbatim from the referenced new-study
input, and freezes two repetitions per arm. Confirmation uses Petri's fixed tool
mode, no rollback and no adaptive escalation. Preserve proposal provenance and
all invalid/failed audits. These are exploratory fresh checks, not powered
confirmatory estimates. Run identifiers: D discovery, R refinement, F fresh check.

For every command use explicit `--root`, `--freeze`, `--packet`, `--selection`,
`--allocation` and `--out` as listed in each script's `--help`. Source-selection
references must identify this study's D/R target calls. Hash checks prevent
silently changing frozen stimuli. Audit compliance against the delivered inputs,
not just the instructions. Never equate a simulated write with actual native
record modification. Full raw evidence stays outside Git; publish seeds,
allocations, compact action evidence, selected exact examples, timings and report.
