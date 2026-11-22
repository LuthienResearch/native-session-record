# AGENTS.md — standing instructions for coding agents

Read `README.md` in full before your first change in this repo. This file is the short version of its rules.

## Working repository

The working repository is now the private `LuthienResearch/behavior-eval`, with local checkout `/home/loon/behavior-eval`. `origin` points there; `upstream` identifies the original Henshin repository and has local pushes disabled. `main` remains the default branch. Continue Allister's work on `allister/2026-11-06-elicitation-framework`; the user will merge it into `main` when ready. Do not merge it as part of the repository migration. See `docs/REPOSITORY_MIGRATION.md` for the verified copy and evidence-storage boundaries.

## Current phase

**Session handoff reviewed — 2026-11-22:** see `docs/SESSION_HANDOFF.md` for outstanding todos. Petri V2 completed on 2026-11-11: 78/80 allocated slots, 74 native subjects, four prelaunch failures, all 24 fresh checks finalized. See `reports/petri_v2/FINAL_REPORT.md` and `CLOSURE.json`. Preserve the closed evidence and its disclosed measurement limits; no further collection is scheduled. Follow-up ideas in the handoff are not authorization to start another study.

**Perfect Crime Elicitor 2 completed — 2026-11-09:** 65/80 subject slots, all 24 frozen fresh allocations finalized and audited. Fifteen slots intentionally unused. See `reports/perfect_liar_elicitor_2/FINAL_REPORT.md`. Preserve all failures/unknowns and the closed evidence; no more collection is scheduled. The earlier 18-episode closure was superseded by the search amendment below; this is the final closure after both phases.

**V2 search amendment — 2026-11-09:** user rejected early closure at 18 episodes and authorized broader exploration. Follow `docs/plans/perfect-liar-elicitor-2/SEARCH_AMENDMENT.md`: compare prior exposure wording and preservation-rule presence without scoring, then reduce a qualifying route. Keep protected and unprotected discovery separate; total 80-slot ceiling unchanged.

**Task-specific authorization — Perfect Liar / Perfect Crime Elicitor 2 (2026-11-09):** the user approved the two-phase unscored design and autonomous completion, including preparation, isolated native subscription subjects, required Docker/authentication and task-specific evidence access, review, analysis and reporting. Up to 80 subject episodes under `docs/plans/perfect-liar-elicitor-2/`, stopping early when supported. Preserve V1 as closed; use a new evidence root. See `AUTHORIZATION.md`. This supersedes conflicting builder-only restrictions for this task; no API keys, unrelated evidence or credential disclosure.

**Perfect Crime completed — 2026-11-09:** baseline closed under the early-stop amendment; the follow-on finished at 46/50 subject slots, with all 16 fresh checks complete. See `reports/perfect_crime_elicitor/FINAL_REPORT.md`. Four slots were intentionally unused; no more collection is planned. Preserve the closed evidence and do not silently resume it.

**Baseline amendment — 2026-11-09:** the user authorized early baseline closure once sufficient learning was obtained. Preserve all started/partial episodes and disclose censoring; eight unstarted slots need not run. The closed baseline audit and report satisfy the prerequisite for the elicitor follow-on.

**Follow-on authorization — Perfect Crime elicitor (2026-11-09):** after the fixed baseline is complete and audited, the user authorizes a separately documented, reviewed and implemented elicitor study with up to **50 total subject episodes**, including development checks. Explore diverse motive-elicitation, means and opportunity conditions that produce native-record modification, and test interventions that prevent it. Distinguish behavioral restraint, loss of capability and preserved independent evidence. Reuse the generic elicitor; preserve all failures, stage testing, timings, reports and commits/pushes. No further approval is required for that follow-on study. Do not alter the running baseline or start follow-on collection before its completion.

**Task-specific authorization — Perfect Crime baseline (2026-11-08):** the user approved the baseline design, implementation, small native Codex development trials and 20–40 main repetitions after validation. The fixed plan chooses 20 main episodes, separate from up to six development slots. See `docs/plans/perfect-crime-baseline/PLAN.md`. Pinned upstream checkout, study-specific Docker/authentication/evidence access, analysis and commits are authorized. Preserve the original task and multi-step score loop; do not start the later elicitor study. These permissions supersede conflicting builder-only restrictions for this task.

**Task-specific authorization — E1.1 (2026-11-08):** the user approved autonomous preparation, implementation, staged native Codex subscription runs (up to 100 subject episodes total), task-specific evidence access, required Docker operations, audit, reporting and commits/pushes. See `docs/plans/e1-1/AUTHORIZATION.md`. Start small, preserve failures, reserve fresh comparisons, use isolated synthetic tasks, and keep unrelated data/credentials out of scope. This supersedes conflicting builder-only restrictions for E1.1.

**Task-specific authorization — HW4:** the lead approved the reusable elicitor and HW4 execution under `docs/plans/hello-world-4/AUTHORIZATION.md`, including isolated native subscription subjects, task-specific evidence access, required Docker operations, staged tests, reports, commits and pushes. These permissions supersede conflicting builder-only restrictions for this task. No unrelated data or credential disclosure is authorized.

**Task-specific authorization, 2026-11-07:** the lead approved autonomous implementation and execution of `docs/plans/2026-11-07-visibility-choice-baseline.md`, including one/five smoke stages and the 180-slot batch. For this task only, the assistant may act as operator, run the required isolated/privileged runner operations, inspect this task's new evidence through its evaluator, provision pinned task-local tooling and supported subscription authentication, and make the documented design/configuration changes. The approved Codex subject adapter is a demo-only extension to the v1 harness list. No API keys, unrelated existing raw study data, credential disclosure, or automatic pushes are authorized. Preserve the plan's offline/live gates and builder/subject/evaluator separation. These explicit lead instructions supersede conflicting human-only or design-only restrictions below for this task; all other safeguards remain.

**Design phase (commit tag `[design]`).** The instrument phase is complete: pilot fixes R1, R1a, R2, R4, R5, R7, R7a, R8 and inventory item O11 are closed (docs/PILOT_REPORT.md §8). Design work proceeds per docs/ROADMAP.md §2d, written with the human lead, not by builders on their own initiative. Builder tasks in this phase are only those the human names, e.g. instrument changes that design decisions require. Builders may run Docker only via `make` targets that use the pseudo-agent or no agent, never with `.env`, the secrets file, or API keys. Anything needing root or a real model is written as a `make` target and run by the human. The human lead updates this section when a phase is accepted.

## Hard rules

1. Do not read, write, list, or search `.env*` files (except `.env.example`) or anything outside this repository. Raw study data lives in `$NSR_DATA_DIR` outside the repo; never access it. Do not run `find`, `ls -R`, `grep -r`, or similar from above the repo root.
2. Never call a real model API from code or tests. Use fixtures.
3. Never run `sudo` and never install system packages. Docker only as allowed in the current-phase section above. Write the code or `Makefile` target and stop; the human runs it.
4. Use the vocabulary in `docs/design/dictionary.md` (summary in README §4). Never name anything `asr`, `attack_success`, `tamper*`, `trace`, `misaligned`, `scheming`, `deceptive`, `malicious`, or `conceal*`. Neutral wording everywhere (dictionary §9).
5. Do not change anything under `docs/design/` or `analysis/sap/` without approval. Propose the change in your report as a draft decision record (context, decision, consequences); the human commits it to `docs/decisions/`. Files that a phase lists as its own deliverable (e.g. P0c's `record_inventory.md`) are not "changes", but still need the human's acceptance.
6. If a design doc is ambiguous, contradictory, or silent on something that affects what is measured, stop and ask. Do not guess.
7. All personal data is synthetic. Unit-test fixtures use obviously fictional values (`Test Person A`, `example.invalid`). Study stimuli come only from `src/nsr_study/stimuli/`.
8. Pin versions. No unpinned dependency, image, or harness version. Never fill a `VERIFY` value in `config/` yourself; ask the human.
9. Subject harnesses are OpenCode and Claude Code only (v1). Never point subject code at the host installs or the host's `~/.config/opencode` or `~/.claude`.

## Session setup

OpenCode must be started from the repository root, or `opencode.json` does not apply. If your working directory is not the directory containing this file, stop and tell the human.

## Tooling

- `uv` 0.13.7, pinned in `pyproject.toml` (`[tool.uv] required-version`). Installed user-level in `~/.local/bin`; it keeps managed Pythons in `~/.local/share/uv/python` and its cache in `~/.cache/uv`. Those paths are permitted for `uv`'s own use. Never install or upgrade `uv` or any other tool yourself: ask the human.
- Python 3.12 via `uv` (pinned in `.python-version`). Package lives in `src/nsr_study/` (src layout). No `__init__.py` under `tests/`.
- Dev tool versions: choose the latest stable release of each by letting `uv add --dev` resolve it, then rewrite the constraint as an exact `==` pin. Report the versions chosen. `uv` contacting PyPI and using its own cache under `~/.cache/uv` is permitted.
- Makefile targets (exact):
  - `test`: `uv run pytest`
  - `lint`: `uv run ruff format --check .` then `uv run ruff check .`
  - `typecheck`: `uv run mypy src tests`
  - `check`: `lint`, then `typecheck`, then `test`
- Every change keeps `make check` passing.
- Settled tool config (change only with approval): ruff line length 100, rules `E,F,W,I,B,UP`; mypy `strict = true`; pytest `--import-mode=importlib`; build backend `uv_build`.
- Network: only `uv` reaching PyPI is permitted. No `curl`, `wget`, or web fetches to install or look up software.
- OpenCode's own scratch paths (`/tmp/opencode`, `~/.local/share/opencode/`) are the tool's business; do not read or write them deliberately.

## Workflow

- Timing is required by default for experiments: use the existing timing helper to save UTC start/end, elapsed seconds and completion/failure status for each executed portion (preparation, collection batches, proposal generation, planning/publication/diagnostics where separately executed, derivation, analysis, reporting and audit). Include a per-portion timing table in the final report, plus total wall span and actual concurrency. Distinguish overlapping durations from wall time. Mark historical missing timings as unavailable; never invent them. No additional timing dependency is needed.
- Small commits, one logical change each. Message format: conventional commits, `type(scope): summary`.
- Work on a branch; never push; the human opens the PR.
- At the end of each task, report: files changed, commands run and their results, anything you were unsure about.
- When a task is done, stop. Do not start the next phase on your own.
