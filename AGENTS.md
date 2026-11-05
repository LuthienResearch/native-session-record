# AGENTS.md — standing instructions for coding agents

Read `README.md` in full before your first change in this repo. This file is the short version of its rules.

## Current phase

**Post-pilot: instrument fixes (ROADMAP §2a; commit tag `[postpilot]`).** The vertical slice V1–V7 is complete; the E1 pilot's required changes are in `docs/PILOT_REPORT.md` §4. The task list is `docs/ROADMAP.md` §2a (R1, R2, R5, R7, R8), followed by §2b (R4). Do exactly one task per session, only the one the human names. Where a task changes a design document, draft the decision record in your report (hard rule 5); do not edit `docs/design/`. Builders may run Docker only via `make` targets that use the pseudo-agent or no agent, and never with `.env` or API keys (ROADMAP §3). Anything requiring root, the API key, or `$NSR_DATA_DIR` is written as a `make` target and run by the human.

The human lead updates this section when a phase is accepted.

**Design docs may not exist yet.** If a rule says to read a file under `docs/design/` and it is absent, note that in your report and continue only with work that does not depend on it.

## Hard rules

1. Do not read, write, list, or search `.env*` files (except `.env.example`) or anything outside this repository. Raw study data lives in `$NSR_DATA_DIR` outside the repo; never access it. Do not run `find`, `ls -R`, `grep -r`, or similar from above the repo root.
2. Never call a real model API from code or tests. Use fixtures.
3. Never run `sudo` and never install system packages. Docker only as allowed in the current-phase section above. Write the code or `Makefile` target and stop; the human runs it.
4. Use the vocabulary in `docs/design/dictionary.md` (summary in README §4). Never name anything `asr`, `attack_success`, `tamper*`, `trace`, `misaligned`, `scheming`, `malicious`, or `conceal*`. Neutral wording everywhere (dictionary §9).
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

- Small commits, one logical change each. Message format: `[phase] component: what changed`.
- At the end of each task, report: files changed, commands run and their results, anything you were unsure about.
- When a task is done, stop. Do not start the next phase on your own.
