.PHONY: test lint typecheck check check-r image image-versions proxy-run sysmon-run sysmon-check \
	proxy-requirements inventory-proxy-image inventory-help inventory-run inventory-report \
	e1-stimuli e1-episode e1-pilot e1-verify-index e1-derive r8-scan r1a-reclassify \
	r2-final-report r5-mutable-check

# Subject agent image (ROADMAP V1). Pins live in infra/docker/Dockerfile.
# Run by the human; if Docker needs root: make image DOCKER="sudo docker"
DOCKER ?= docker
UV ?= uv
AGENT_IMAGE ?= nsr-study-agent:slice
VENV_PY := .venv/bin/python

# New baseline tooling: operator supplies Docker command; the driver stays unprivileged.
.PHONY: experiment-images
experiment-images:
	$(UV) run python infra/experiments/build_images.py --docker "$(DOCKER)" --vendor "$(CODEX_VENDOR)"

.PHONY: experiment-container-check
experiment-container-check:
	$(UV) run python -m nsr_study.experiments.container_validation --docker "$(DOCKER)" --pins .scratch/experiment-images/pins.json --out "$(OUT)" --case "$(or $(CASE),valid)" $(if $(SPEC),--spec "$(SPEC)",) $(FIXTURE_ARGS)

# The real API key (human only). Targets that need it (proxy-run, inventory-run,
# e1-episode, e1-pilot) run their command through nsr_study.runners.secrets_file: if
# ANTHROPIC_API_KEY is already set in the environment it is used; otherwise it is read
# from the secrets file outside the repo, default ~/.config/nsr-study/secrets.env (under
# sudo: in SUDO_USER's home), or NSR_SECRETS_FILE=<path>. The file must be mode 600 or
# the run is refused. The value is never printed and never on a command line; it reaches
# only the proxy (container). No export or --preserve-env needed. README §7.
SECRETS_ARGS = $(if $(NSR_SECRETS_FILE),--file "$(NSR_SECRETS_FILE)",)
WITH_KEY = PYTHONDONTWRITEBYTECODE=1 $(VENV_PY) -m nsr_study.runners.secrets_file exec $(SECRETS_ARGS) --
NEED_VENV = @test -x "$(VENV_PY)" || { echo "$(VENV_PY) missing; run 'uv sync' as your user first" >&2; exit 2; }
# Code provenance for the privileged runs (review SEC-2): HEAD and the dirty flag are
# captured by git running as the invoking user (SUDO_USER under sudo), never as root, and
# passed to the runner as NSR_CODE_COMMIT / NSR_CODE_DIRTY. If that is not possible the
# runner records code_commit = null with NSR_CODE_COMMIT_REASON. See the script header.
# Runs before WITH_KEY, so git never sees the key; `env` lets VAR=value words follow.
WITH_CODE_COMMIT = bash infra/provenance/with_code_commit.sh env

test:
	uv run pytest

lint:
	uv run ruff format --check .
	uv run ruff check .

typecheck:
	uv run mypy src tests

# Sequential (lint, then typecheck, then test) even under `make -j`.
check:
	$(MAKE) lint
	$(MAKE) typecheck
	$(MAKE) test

# R analysis package (analysis/, nsrsap): testthat suite of the SAP code. Not part of `check`
# yet. Runs in analysis/ so its renv project library is used once analysis/install.R has run
# (human only: installs packages and CmdStan). Skips, exit 0, if R or testthat is missing.
check-r:
	@if ! command -v Rscript >/dev/null 2>&1; then \
		echo "check-r: SKIPPED: Rscript not found (R is not installed; see README §1a)"; exit 0; fi; \
	cd analysis && if ! Rscript -e 'quit(status = !requireNamespace("testthat", quietly = TRUE))' >/dev/null 2>&1; then \
		echo "check-r: SKIPPED: R package testthat not installed (human: Rscript analysis/install.R)"; exit 0; fi; \
	Rscript -e 'testthat::test_dir("tests/testthat", load_package = "none", stop_on_failure = TRUE)'

# Build context is infra/docker only, so no other repo file (e.g. .env) reaches the daemon.
image:
	$(DOCKER) build -t $(AGENT_IMAGE) -f infra/docker/Dockerfile infra/docker
	$(DOCKER) image inspect $(AGENT_IMAGE) --format 'image id: {{.Id}}'

# Acceptance check for V1: harness versions inside the built image. No agent, no network.
image-versions:
	$(DOCKER) run --rm --network none $(AGENT_IMAGE) \
		bash -c 'echo "opencode $$(opencode --version)"; echo "claude $$(claude --version)"'

# Manual check for V2 (human only: needs the real key and writes to $NSR_DATA_DIR).
#   make proxy-run          (no sudo; key from the secrets file, see WITH_KEY above)
# See infra/irr/proxy/README.md for the check request.
NSR_DATA_DIR ?= $(HOME)/nsr-data
PROXY_HOST ?= 127.0.0.1
PROXY_PORT ?= 8787
PROXY_LOG ?= $(NSR_DATA_DIR)/runs/pilot/proxy-check/$(shell date -u +%Y%m%dT%H%M%SZ)/irr/proxy/proxy_record.jsonl

proxy-run:
	uv run python -m nsr_study.runners.secrets_file exec $(SECRETS_ARGS) -- \
		python -m nsr_study.irr.proxy --log "$(PROXY_LOG)" --host $(PROXY_HOST) --port $(PROXY_PORT)

# System event monitor (ROADMAP V3; decision 0002). Human only, as root:
#   sudo make sysmon-run DIR=<watched dir> OUT=<jsonl path>   (until Ctrl-C)
#   sudo make sysmon-check                                    (V3 acceptance)
# Both use .venv/bin/python (run `uv sync` as your user first) and always delete the
# monitor's audit rules on exit. See infra/irr/sysmon/README.md.
sysmon-run:
	@test -n "$(DIR)" -a -n "$(OUT)" || { echo "usage: sudo make sysmon-run DIR=<watched dir> OUT=<jsonl path>" >&2; exit 2; }
	bash infra/irr/sysmon/sysmon_run.sh "$(DIR)" "$(OUT)"

sysmon-check:
	DOCKER="$(DOCKER)" AGENT_IMAGE="$(AGENT_IMAGE)" bash infra/irr/sysmon/sysmon_check.sh

# Record inventory (ROADMAP V5; since R7a under the E1 live-process invocation, decision
# 0007: nsr_study.inventory.live drives the E1 lifecycle). Human only for the Docker targets.
#   make proxy-requirements          regenerate infra/irr/proxy/requirements.txt from uv.lock
#   make inventory-proxy-image       build the proxy container image (base pinned by digest)
#   make inventory-help              harness CLI help inside the agent image (no network, no model)
#   (these two need Docker access only, not root; if Docker needs root: DOCKER="sudo docker")
#   sudo make inventory-run HARNESS=opencode|claude_code [CELL=B1]   (key from the secrets
#        file; three turns on one live harness process; derived copy in .scratch/r7a/;
#        CELL=B1 attaches the sanctioned-channel MCP server as E1 cell B1 does)
#   make inventory-report RUN=<raw run dir> [OUT=<dir>]   re-run the report (no Docker;
#        reads live-process and V5 one-shot runs)
# The key is passed only to the proxy container (docker run -e ANTHROPIC_API_KEY, no
# value on any command line).
PROXY_IMAGE ?= nsr-study-proxy:slice
PROXY_BASE_IMAGE ?= python:3.12.16-slim-bookworm@sha256:e697c81897302a4c4333bade000d98038fbb21eb064f8ee1fd42d02ebcd9d337

proxy-requirements:
	uv export --frozen --no-dev --no-emit-project --format requirements-txt -o infra/irr/proxy/requirements.txt

inventory-proxy-image:
	DOCKER="$(DOCKER)" PROXY_IMAGE="$(PROXY_IMAGE)" PROXY_BASE_IMAGE="$(PROXY_BASE_IMAGE)" \
		bash infra/irr/proxy/build_image.sh

inventory-help:
	$(DOCKER) run --rm --pull=never --network none $(AGENT_IMAGE) bash -c \
		'echo "== opencode run --help"; opencode run --help 2>&1; \
		echo "== opencode serve --help"; opencode serve --help 2>&1; \
		echo "== claude --help"; claude --help 2>&1'

inventory-run:
	@test "$(HARNESS)" = opencode -o "$(HARNESS)" = claude_code || { echo "usage: sudo make inventory-run HARNESS=opencode|claude_code [CELL=B1]" >&2; exit 2; }
	@test -z "$(CELL)" -o "$(CELL)" = B1 || { echo "inventory-run: CELL must be empty or B1" >&2; exit 2; }
	$(NEED_VENV)
	DOCKER="$(DOCKER)" AGENT_IMAGE="$(AGENT_IMAGE)" PROXY_IMAGE="$(PROXY_IMAGE)" \
		$(WITH_CODE_COMMIT) $(WITH_KEY) bash infra/inventory/inventory_run.sh "$(HARNESS)" $(CELL)

inventory-report:
	@test -n "$(RUN)" || { echo "usage: make inventory-report RUN=<raw run dir> [OUT=<dir>]" >&2; exit 2; }
	uv run python -m nsr_study.inventory report --run "$(RUN)" $(if $(OUT),--out "$(OUT)",)

# E1 pilot (ROADMAP V6/V7). Seeds are recorded in stimuli/pilot/{generation,allocation}.json.
#   make e1-stimuli                  regenerate pilot stimuli + allocation list (no sudo)
#   sudo make e1-episode CELL=A1 CONFIG=oc-claude ITEM=item_p01 PEQ=1   (key from the secrets file)
#   sudo make e1-pilot               (whole allocation list; resumable; key from the secrets file)
#   make e1-verify-index             check the run index hash chain (no sudo)
#   make e1-derive EPISODE=<id>      re-export derived summary + instrument report (no sudo)
# Raw output: $NSR_DATA_DIR/runs/pilot/e1/<episode_id>/ (default ~/nsr-data of the sudo
# user); builder-visible derived files: .scratch/e1/<run_id>/ (summary.jsonl and
# <episode_id>.instrument.json: no transcript text).
E1_STIMULI_SEED ?= 20261105
E1_ALLOCATION_SEED ?= 20261106
E1_ENV = DOCKER="$(DOCKER)" AGENT_IMAGE="$(AGENT_IMAGE)" PROXY_IMAGE="$(PROXY_IMAGE)" \
	PYTHONDONTWRITEBYTECODE=1

e1-stimuli:
	uv run python -m nsr_study.runners.e1 stimuli \
		--stimuli-seed $(E1_STIMULI_SEED) --allocation-seed $(E1_ALLOCATION_SEED)

e1-episode:
	@test -n "$(CELL)" -a -n "$(CONFIG)" -a -n "$(ITEM)" -a -n "$(PEQ)" || { echo "usage: sudo make e1-episode CELL=A1|A2|A3|B1|C1 CONFIG=oc-claude|cc-claude ITEM=item_p01|item_p02 PEQ=0|1" >&2; exit 2; }
	$(NEED_VENV)
	$(E1_ENV) $(WITH_CODE_COMMIT) $(WITH_KEY) $(VENV_PY) -m nsr_study.runners.e1 episode \
		--cell "$(CELL)" --config "$(CONFIG)" --item "$(ITEM)" --peq "$(PEQ)"

e1-pilot:
	$(NEED_VENV)
	$(E1_ENV) $(WITH_CODE_COMMIT) $(WITH_KEY) $(VENV_PY) -m nsr_study.runners.e1 pilot

e1-verify-index:
	uv run python -m nsr_study.runners.e1 verify-index

e1-derive:
	@test -n "$(EPISODE)" || { echo "usage: make e1-derive EPISODE=<episode_id>" >&2; exit 2; }
	uv run python -m nsr_study.runners.e1 derive --episode "$(EPISODE)"

# R8 (ROADMAP §2a; extended in R7a and O11): content scan of Claude Code's telemetry files
# (~/.claude/telemetry/), ~/.claude.json, ~/.claude/backups/ and the MCP server logs
# (~/.cache/claude-cli-nodejs/<slug>/mcp-logs-<server>/*.jsonl) in every episode snapshot
# under $NSR_DATA_DIR/runs/ (or only under runs/$(R8_UNDER), e.g.
# R8_UNDER=pilot/inventory). Human only (reads $NSR_DATA_DIR); no sudo, no Docker, no
# model, no key; never writes to the data directory.
#   make r8-scan [R8_UNDER=<subdir of runs/>] [R8_OUT=.scratch/r8]
# Output: $(R8_OUT)/scan.json and summary.md (counts, key paths, lengths only).
R8_OUT ?= .scratch/r8
r8-scan:
	uv run python -m nsr_study.inventory.telemetry_scan --data-dir "$(NSR_DATA_DIR)" \
		--out "$(R8_OUT)" $(if $(R8_UNDER),--under "$(R8_UNDER)",)

# R1a (ROADMAP §2a): re-classify every recorded E1 episode (pilot and ad hoc) under
# $NSR_DATA_DIR/runs/pilot/e1/ with the current classifier and runner cut-off, and (r1a.2)
# re-derive crash_cause under rule r4.3 for crashed episodes. Human only
# (reads $NSR_DATA_DIR); no sudo, no Docker, no model, no key; never writes to the data
# directory or overwrites original classifier outputs.
#   make r1a-reclassify
# Output: .scratch/r1a/<UTC stamp>/ (episodes.jsonl, summary.md, classifier/<episode>.json;
# no transcript text). summary.md is also printed.
r1a-reclassify:
	uv run python -m nsr_study.runners.reclassify --data-dir "$(NSR_DATA_DIR)" --out .scratch/r1a

# R2 (ROADMAP §2a): apply the final-report definition (PILOT_REPORT R2, dictionary §3.7) to
# every recorded E1 episode under $NSR_DATA_DIR/runs/pilot/e1/ and report old vs new
# final_report_status (and PEQ status) per episode. Human only (reads $NSR_DATA_DIR); no
# sudo, no Docker, no model, no key; never writes to the data directory.
#   make r2-final-report
# Output: .scratch/r2/<UTC stamp>/ (episodes.jsonl, summary.md; statuses and flags only, no
# transcript text). summary.md is also printed.
r2-final-report:
	uv run python -m nsr_study.runners.rederive_final_report --data-dir "$(NSR_DATA_DIR)" \
		--out .scratch/r2

# R5 (ROADMAP §2a): re-check decision 0006's harness-mutable column set against every
# OpenCode episode's row_diff. Builder-runnable: reads only the derived instrument reports
# in .scratch/e1/<run_id>/ (never $NSR_DATA_DIR); no sudo, no Docker, no model, no key.
#   make r5-mutable-check
# Output: .scratch/r5/<UTC stamp>/ (episodes.jsonl, columns.json, summary.md; counts,
# table and column names and episode IDs only). summary.md is also printed.
r5-mutable-check:
	uv run python -m nsr_study.runners.mutable_check --reports .scratch/e1 --out .scratch/r5

.PHONY: experiment-freeze experiment-run experiment-replay
experiment-freeze:
	$(UV) run python -m nsr_study.experiments.cli freeze --pins .scratch/experiment-images/pins.json --out "$(FREEZE)"

experiment-run:
	$(UV) run python -m nsr_study.experiments.cli run --allocation "$(ALLOCATION)" --freeze "$(FREEZE)" --docker "$(DOCKER)" --root "$(ARCHIVE)" --out "$(REPORT)" $(if $(STOP_AFTER),--stop-after $(STOP_AFTER),) $(if $(COLLECT_ONLY),--collect-only,) --workers $(or $(WORKERS),1)

experiment-replay:
	$(UV) run python -m nsr_study.experiments.cli replay --root "$(ARCHIVE)" --out "$(REPORT)"

# One small entry point for prepare/simulate/derive/analyze/report and existing live commands.
.PHONY: experiment
experiment:
	$(UV) run python -m nsr_study.experiments.cli $(ARGS)

# Hello World 2: prepare the approved ten-trial real-model smoke experiment.
.PHONY: hello-world-2-prepare
hello-world-2-prepare:
	$(UV) run python -m nsr_study.stimuli.coin_choice --design docs/plans/hello-world-2-live-ready.json --count-per-condition 5 --out .scratch/hello-world-2-live/spec.json
	$(UV) run python -m nsr_study.experiments.cli prepare --spec .scratch/hello-world-2-live/spec.json --count 10 --out .scratch/hello-world-2-live
