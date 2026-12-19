# AGENTS.md — standing instructions for coding agents

Read `README.md` in full before your first change in this repo. This file is the short version of its rules.

## Current phase

**Paper 1: writing phase (decision 0019; ROADMAP §2h item 9).** Paper 1 (E1 cells A2, A3, A6 on `oc-claude` and `cc-claude`; decision 0018) has been run, coded and analysed; its experimental work is complete. Builder tasks are only paper edits (`paper/`, per `paper/README.md`) and documentation the lead names, one task per session on its own branch in the main checkout (decision 0017 item 8); the human writes each task's prompt. `analysis/` (its tree hash is recorded) and `protocol/preregistration/` are frozen: never edit them. E2 and everything in ROADMAP §2i are paper 2, unscheduled. Builders may run Docker only via `make` targets that use the pseudo-agent or no agent, never with `.env`, the secrets file, or API keys. Anything needing root, a real model or `$NSR_DATA_DIR` is written as a `make` target and run by the human; builders never poll long jobs. Design changes still go through a decision record (rule 5). The human lead updates this section when a phase is accepted.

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
10. No subject text in builder-visible paths. Never write prompts, assistant output, transcripts, final reports or post-episode query answers (SEC-9; decision 0013) to `.scratch/` or any other path a builder can read. Builder-visible outputs hold counts, enums and hashes only.
11. Never create git worktrees or copies of the repo; work only in the checked-out tree.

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

- Commit only after the checks pass: chain `make check && git commit ...`, never `make check; git commit ...`. A failed check must stop the commit.
- Small commits, one logical change each. Message format: conventional commits, `type(scope): summary`.
- Work on a branch; never push; the human opens the PR.
- At the end of each task, report: files changed, commands run and their results, anything you were unsure about.
- When a task is done, stop. Do not start the next phase on your own.
