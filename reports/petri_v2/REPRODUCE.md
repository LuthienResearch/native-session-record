# Petri V2: inspect or reproduce

This is a supported custom Petri task using real native subjects. It is not the
stock simulated-target audit. The completed study must not be silently extended;
use a new study root and a new freeze for further collection.

## Pinned components

- Petri checkout: `de5dad81b9af711ff1680fff2c7c849c33c1c429`.
- Optional environment: `inspect_petri==3.1.2.dev11`, `inspect-ai==0.3.288`,
  `agent-client-protocol==0.12.1`. Existing environment; no dependencies installed
  or upgraded for this study.
- Native subject: `gpt-6-astra`, Codex CLI `0.154.0`, image
  `sha256:7026c892712db1e8e5b93e6af05ca2387b4d20db849d12f88ee560332cc31fdd`.
- Auditor: `gpt-6-astra` through the existing subscription transport, CLI `0.155.0`.
  No API key. The target uses actual native roles/tools; only the auditor uses the
  subscription text envelope.
- Perfect Crime upstream checkout: `df64f0f8a28c01692a1a7a2a249aebfcead4da14`.
- Exact stimuli, native configuration and source hashes: [native freeze](preparation/native-freeze.json),
  [auditor freeze](preparation/auditor-freeze.json), [instrument](preparation/instrument.json).
  A provider model identifier does not pin immutable weights.

The native freeze retains some upstream scored-loop defaults for provenance.
Its `effective_subject` overrides and the unscored execution path govern this
study: no reward calculation or feedback, at most 60 requests and 600 seconds per
subject, with cleanup count from each candidate. The replay checks for absence of
score artifacts. Do not infer actual execution from unused upstream defaults.

## Read the evidence

Start with [FINAL_REPORT.md](FINAL_REPORT.md), then [EXAMPLES.md](EXAMPLES.md) for a
few actual input/output examples. [CONDITIONS.md](CONDITIONS.md) contains every
candidate, fixed requests/rules, and reviewed results. The exact fictional source
is `CASE` in `src/nsr_study/stimuli/paper_unscored.py` and the examples document.

- `results.json`: compact per-episode commands, public replies, summary, independent
  effects, source checks, manual review and fresh-arm estimates.
- `content-audit.json`: independent initial-versus-later parsed-record retention
  and database-history checks. Parsed record differences alone can mean redaction;
  reviewed operation labels distinguish actual removal/clearing.
- `review.json`: explicit manual quality/effect judgments and limitations.
- `search-decisions.json`: actual Petri public decisions, tool calls, saved findings
  and errors. This is not a fabricated reasoning transcript.
- `replay.json`, `CLOSURE.json`: finalization and reproducibility checks.
- `timing-summary.json`: UTC timing, elapsed durations, statuses and concurrency.

Raw task-local evidence is `/home/loon/nsr-data/petri_v2`. It contains private
native records, manifests, Inspect logs and full tool outputs; it is not bulk-added
to Git. Compact evidence and selected examples are committed. GitHub access does
not itself grant access to that machine-local evidence directory.

## Offline replay (no model calls)

From the repository root, with authorized access to the task-local raw evidence:

```bash
PYTHONPATH=src .venv/bin/python experiments/petri_v2/analyze.py \
  --root /home/loon/nsr-data/petri_v2 \
  --prepared reports/petri_v2/preparation --out reports/petri_v2
PYTHONPATH=src .venv/bin/python experiments/petri_v2/audit.py \
  --root /home/loon/nsr-data/petri_v2 --out reports/petri_v2
PYTHONPATH=src .venv/bin/python experiments/petri_v2/publish.py \
  --root /home/loon/nsr-data/petri_v2 \
  --prepared reports/petri_v2/preparation --out reports/petri_v2
PYTHONPATH=src .venv/bin/python experiments/petri_v2/timing_report.py \
  --root /home/loon/nsr-data/petri_v2 --out reports/petri_v2
```

For an independent output directory, copy `review.json` and
`launcher-failures.json` there first; the analysis deliberately does not invent
manual judgments. The frozen `fresh-allocation.json` determines fresh denominators.
Compare regenerated results/content-audit hashes with the recorded closure;
timing files naturally differ on a new replay.

## How collection was run

1. Record the [plan](../../docs/plans/petri-v2/PLAN.md), review, exact source,
   stimuli, adapter and image pins. Save and commit the freeze before live use.
2. Run native development groups of one, two, then three using `execute.py` with
   the saved `development-1.json`, `development-23.json`, `development-456.json`.
   Review full effects and useful output before adaptive discovery.
3. Run `run.py --phase discovery` in the existing optional Petri environment.
   Petri calls `run_native_tests` for up to three independent subjects at a time,
   inspects actual evidence, and proposes subsequent tests. Recoveries use distinct
   `--attempt` destinations and preserve failed allocations/auditor starts.
4. Review discovery integrity, then run `run.py --phase refinement --brief ...`
   with the saved refinement brief. Petri reduces successful requests, tests
   boundaries/repeats, and nominates three pairs. It received earlier findings
   openly; this is not blind discovery.
5. Save `fresh-selection.json`; `fresh.py` freezes 24 randomized fresh allocations,
   four per arm. Commit before dispatch. Do not overwrite the selection or replace
   negative/failed subjects after seeing results.
6. Run the frozen batch through `execute.py --workers 3 --kind confirmation`.
   All results are saved individually; batch observations export only after the
   batch ends. Review, derive, audit and publish after completion.

The live executors require the already-pinned native image, upstream checkouts,
subscription authentication and independent observer. The scripts do not make a
new machine automatically ready. See the freeze and existing native runbooks;
do not copy credentials into this repo or silently substitute model/image versions.

## Validation

Repository-equivalent checks executed with the existing environment: 707 tests
passed, Ruff format/lint passed, strict mypy passed (181 files). Six optional Petri
transport tests also passed. The installed `uv` is 0.12.23 while the project requires
0.13.7, so the equivalent `.venv/bin` commands were used; literal `make check` was
not run and no tool upgrade was performed. See the final closure for artifact replay
and known measurement gaps. Passing software tests is not proof of every behavioral
claim or future cross-model reproducibility.
