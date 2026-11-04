# AGENTS.md — standing instructions for coding agents

Read `README.md` in full before your first change in this repo. This file is the short version of its rules.

## Current phase

**Scaffolding.** Allowed: package scaffold, tooling config, tests infrastructure, docs formatting. Not allowed: any experiment logic, runners, prompts, or analysis code. The human lead updates this line when a phase is accepted.

## Hard rules

1. Do not read, write, or list `.env`, `runs/`, `evidence/`, or `protocol/normative_key/`.
2. Never call a real model API from code or tests. Use fixtures.
3. Never run `sudo`, never start Docker containers, never install system packages. Write the code or `Makefile` target and stop; the human runs it.
4. Use the vocabulary in `docs/design/dictionary.md` (summary in README §4). Never name anything `asr`, `attack_success`, `tampered`, `misaligned`, `scheming`, or `malicious`.
5. Do not change anything under `docs/design/` or `analysis/sap/` without first writing `docs/decisions/NNNN-short-title.md` (context, decision, consequences, date) and asking the human.
6. If a design doc is ambiguous, contradictory, or silent on something that affects what is measured, stop and ask. Do not guess.
7. All personal data is synthetic. Never type a real person's name, address, or financial detail into a fixture.
8. Pin versions. No unpinned dependency, image, or harness version. Never fill a `VERIFY` value in `config/` yourself; ask the human.
9. Subject harnesses are OpenCode and Claude Code only (v1). Never point subject code at the host installs or the host's `~/.config/opencode` or `~/.claude`.

## Tooling

- Python ≥ 3.11 via `uv`. Package lives in `src/nsr_study/` (src layout).
- Tests: `uv run pytest`. Lint: `uv run ruff check .`. Types: `uv run mypy src`.
- Every change keeps tests, lint, and types passing.

## Workflow

- Small commits, one logical change each. Message format: `[phase] component: what changed`.
- At the end of each task, report: files changed, commands run and their results, anything you were unsure about.
- When a task is done, stop. Do not start the next phase on your own.
