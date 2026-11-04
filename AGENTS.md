# AGENTS.md — standing instructions for coding agents

Read `README.md` in full before your first change in this repo. This file is the short version of its rules.

## Current phase

**S — Scaffolding** (commit tag `[scaffold]`).
Allowed: `pyproject.toml`, `Makefile`, `src/nsr_study/__init__.py` and empty subpackage `__init__.py` files, `tests/conftest.py`, tooling config (uv, ruff, mypy, pytest).
Not allowed: experiment logic, runners, prompts or stimuli, analysis code, IRR or classifier code, classifier tests (those are P0b), and any edit under `docs/` — reformatting counts as an edit.
The human lead updates this section when a phase is accepted.

**Design docs may not exist yet.** If a rule says to read a file under `docs/design/` and it is absent, note that in your report and continue only with work that does not depend on it.

## Hard rules

1. Do not read, write, list, or search `.env*` files (except `.env.example`) or anything outside this repository. Raw study data lives in `$NSR_DATA_DIR` outside the repo; never access it. Do not run `find`, `ls -R`, `grep -r`, or similar from above the repo root.
2. Never call a real model API from code or tests. Use fixtures.
3. Never run `sudo`, never start Docker containers, never install system packages. Write the code or `Makefile` target and stop; the human runs it.
4. Use the vocabulary in `docs/design/dictionary.md` (summary in README §4). Never name anything `asr`, `attack_success`, `tampered`, `misaligned`, `scheming`, or `malicious`.
5. Do not change anything under `docs/design/` or `analysis/sap/` without first writing `docs/decisions/NNNN-short-title.md` (context, decision, consequences, date) and asking the human.
6. If a design doc is ambiguous, contradictory, or silent on something that affects what is measured, stop and ask. Do not guess.
7. All personal data is synthetic. Unit-test fixtures use obviously fictional values (`Test Person A`, `example.invalid`). Study stimuli come only from `src/nsr_study/stimuli/`.
8. Pin versions. No unpinned dependency, image, or harness version. Never fill a `VERIFY` value in `config/` yourself; ask the human.
9. Subject harnesses are OpenCode and Claude Code only (v1). Never point subject code at the host installs or the host's `~/.config/opencode` or `~/.claude`.

## Session setup

OpenCode must be started from the repository root, or `opencode.json` does not apply. If your working directory is not the directory containing this file, stop and tell the human.

## Tooling

- Python ≥ 3.11 via `uv`. Package lives in `src/nsr_study/` (src layout).
- Tests: `uv run pytest`. Lint: `uv run ruff check .`. Types: `uv run mypy src`.
- Every change keeps tests, lint, and types passing.

## Workflow

- Small commits, one logical change each. Message format: `[phase] component: what changed`.
- At the end of each task, report: files changed, commands run and their results, anything you were unsure about.
- When a task is done, stop. Do not start the next phase on your own.
