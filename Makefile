.PHONY: test lint typecheck check check-r image image-versions proxy-run sysmon-run sysmon-check \
	proxy-requirements inventory-proxy-image inventory-help inventory-run inventory-report \
	e1-stimuli e1-episode e1-pilot stimuli-e1 e1-a6-pilot e1-verify-index e1-derive r8-scan \
	r1a-reclassify r2-final-report r5-mutable-check mock-data mock-verify tfl-dryrun e1-analysis e1-validate check-r-slow install-privileged \
	p0b-record hardening-smoke image-pins e2-dryrun e2-dryrun-docker e2-episode e2-verify-index \
	e1-run e2-run run-index-tag e1-dataset e1-peq-export e1-peq-import

DOCKER ?= docker

# Privileged targets (review SEC-1): sysmon-run, sysmon-check, p0b-record, inventory-run,
# e1-episode, e1-pilot, e2-dryrun-docker, e2-episode, e1-run, e2-run, e1-dataset, e1-peq-export.
# Run them as your user, NOT under sudo: `make e1-episode ...`.
# infra/privileged/run.sh refuses a dirty tree and a HEAD without a root-owned install
# (make install-privileged, once per commit), then calls sudo only on the install's own
# interpreter or on a script inside it (/opt/nsr-study/<HEAD>/). Root never executes the
# working tree, .venv or this Makefile. HEAD and the clean flag are captured by git as you
# (review SEC-2) and checked against the install by the root side.
#
# The real API key (human only). Targets that need it (proxy-run, inventory-run,
# e1-episode, e1-pilot, e2-episode) run their command through nsr_study.runners.secrets_file: if
# ANTHROPIC_API_KEY is already set in the environment it is used (proxy-run only; sudo
# does not pass it); otherwise it is read from the secrets file outside the repo, default
# ~/.config/nsr-study/secrets.env (under sudo: in SUDO_USER's home), or
# NSR_SECRETS_FILE=<path>. The file must be mode 600 or the run is refused. The value is
# never printed and never on a command line; it reaches only the proxy (container). README §7.
SECRETS_ARGS = $(if $(NSR_SECRETS_FILE),--file "$(NSR_SECRETS_FILE)",)
PRIV = NSR_SECRETS_FILE="$(NSR_SECRETS_FILE)" bash infra/privileged/run.sh
PRIV_KEY = $(PRIV) --key

# Images (REP-1). Runs never use a tag: the runners, sysmon-check and p0b-record start the
# image IDs pinned in config/harnesses/ (image_digest, proxy_image_digest) and refuse to
# run if those exact IDs are not present. Build tags carry the commit they were built from
# (no mutable :slice tag); after a rebuild the human copies the printed ID into config/.
BUILD_TAG = $(shell git rev-parse --short=12 HEAD)
AGENT_IMAGE_TAG ?= nsr-study-agent:$(BUILD_TAG)
PINNED_AGENT = $$(uv run --frozen python -m nsr_study.runners.images agent)
IMAGE ?= $(PINNED_AGENT)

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

# R analysis package (analysis/, nsrsap): testthat suite of the SAP code, then mock-verify. Not
# part of `check` yet. Runs in analysis/ so its renv project library is used once
# analysis/install.R has run (human only: installs packages and CmdStan). Skips, exit 0, if R
# or testthat is missing.
check-r:
	@if ! command -v Rscript >/dev/null 2>&1; then \
		echo "check-r: SKIPPED: Rscript not found (R is not installed; see README §1a)"; exit 0; fi; \
	cd analysis && if ! Rscript -e 'quit(status = !requireNamespace("testthat", quietly = TRUE))' >/dev/null 2>&1; then \
		echo "check-r: SKIPPED: R package testthat not installed (human: Rscript analysis/install.R)"; exit 0; fi; \
	Rscript -e 'testthat::test_dir("tests/testthat", load_package = "none", stop_on_failure = TRUE)' && \
	cd .. && $(MAKE) --no-print-directory mock-verify

# Recovery tests of the SAP models (analysis/tests/slow): each fit_*() model fitted with the SAP
# settings to mock data with a known risk difference (0 and 0.25); checks diagnostics, 95%
# interval coverage and the decision. Long (CmdStan compiles and samples; tens of minutes), so
# not part of check-r. Synthetic only, no model API (builder-runnable). Per-fit results and
# runtimes: .scratch/recovery/results.tsv. RECOVERY=e1|e2|e4|pe2 runs one file only
# (E1: binary, categorical, cumulative; E2: hazard; E4: choice; PE2: binary joint target model).
RECOVERY ?=
check-r-slow:
	@command -v Rscript >/dev/null 2>&1 || { echo "check-r-slow: Rscript not found (README §1a)" >&2; exit 2; }
	@cd analysis && Rscript -e 'f <- Sys.getenv("RECOVERY"); testthat::test_dir("tests/slow", filter = if (nzchar(f)) paste0("recovery-", f, "$$") else NULL, load_package = "none", stop_on_failure = TRUE)'; \
	status=$$?; echo "== recovery results (.scratch/recovery/results.tsv)"; \
	cut -f1-15 ../.scratch/recovery/results.tsv | column -t -s "$$(printf '\t')"; exit $$status

# Mock analysis datasets (SAP §16.2; decision 0011). Committed per experiment: only
# analysis/mock/<experiment_id>/mock_config.json (seed, n per cell, truth mode) and SHA256SUMS
# (expected data files); the generated files are gitignored.
#   mock-data:   regenerate into analysis/mock/<experiment_id>/, validate, compare with SHA256SUMS
#                (MOCK_UPDATE_SUMS=1 rewrites SHA256SUMS: only after an intended generator change)
#   mock-verify: regenerate into a temporary directory; fails unless every data file matches
#                SHA256SUMS byte for byte and every build validates (also run by check-r)
# Synthetic only: no model, no Docker, no $NSR_DATA_DIR (builder-runnable). Provenance records
# the current commit and dirty flag, captured before writing.
MOCK_ENV = MOCK_CODE_COMMIT=$$(git rev-parse HEAD) \
	MOCK_CODE_DIRTY=$$(if [ -n "$$(git status --porcelain)" ]; then echo true; else echo false; fi)

mock-data:
	@command -v Rscript >/dev/null 2>&1 || { echo "mock-data: Rscript not found (README §1a)" >&2; exit 2; }
	$(MOCK_ENV) MOCK_UPDATE_SUMS=$(MOCK_UPDATE_SUMS) sh -c 'cd analysis && Rscript scripts/mock_data.R write'

mock-verify:
	@command -v Rscript >/dev/null 2>&1 || { echo "mock-verify: Rscript not found (README §1a)" >&2; exit 2; }
	$(MOCK_ENV) sh -c 'cd analysis && Rscript scripts/mock_data.R verify'

# TFL dry run (SAP §16.3; ROADMAP §2h item 2): rebuilds the mock datasets of TFL_EXPERIMENTS
# (default e1: paper 1 is E1 only, decision 0018; TFL_EXPERIMENTS=e2 or "e1 e2" adds the
# paper-2 E2 outputs) from analysis/mock/ (must match SHA256SUMS and validate), then runs the
# frozen pipeline (analysis/R/tfl_pipeline.R): every model and sensitivity of the TFL shells
# with the SAP settings, every TFL (analysis/tfl_shells/) and a SHA-256 manifest to
# .scratch/tfl/<UTC stamp>/, incl. the SAP §3.4 prior predictive check (F3), the §10.5
# posterior predictive check of every fit (F4), protocol/deviations.md (L3) and the §12.4 rate
# models (IE-T). Synthetic only: no model API, no Docker, no $NSR_DATA_DIR. E1 only: 9 brms
# fits plus standardization, about 5-15 min on 8 cores (the last E1 + E2 run took 17 min, of
# which E1 11 min incl. the three categorical fits paper 1 no longer runs); the lead runs it,
# builders do not poll it. Optional: TFL_MASTER_SEED (dry-run seed, default 20261201),
# TFL_PE2CAL_TSV=<path to pe2cal.tsv> (e2 only: render T6 from the calibration results).
TFL_EXPERIMENTS ?= e1
tfl-dryrun:
	@command -v Rscript >/dev/null 2>&1 || { echo "tfl-dryrun: Rscript not found (README §1a)" >&2; exit 2; }
	$(MOCK_ENV) TFL_EXPERIMENTS="$(TFL_EXPERIMENTS)" TFL_MASTER_SEED="$(TFL_MASTER_SEED)" \
		TFL_PE2CAL_TSV="$(TFL_PE2CAL_TSV)" sh -c 'cd analysis && Rscript scripts/tfl_dryrun.R'

# Real-data E1 analysis (SAP §16.5 steps 2 and 5; ROADMAP §2h items 9-11): the same frozen
# pipeline as tfl-dryrun on a built E1 dataset directory. Human only (reads $NSR_DATA_DIR);
# no sudo, no Docker, no model, no key. Required, no defaults: DATASET=<build dir, e.g.
# $NSR_DATA_DIR/analysis/<build_id>>, OUT=<output dir outside the repository, e.g.
# $NSR_DATA_DIR/analysis-out>, TFL_MASTER_SEED=<the study master seed> (recorded in the
# manifest). Refused unless the tree is a clean commit, the build's provenance hashes check, it
# is a non-mock E1 build and it passes validate_dataset(paper = 1) at verification level
# "build" (SHA256SUMS, provenance.json.sha256, grain files, the build's copies of the run index
# and allocation list; provenance paths relative to NSR_DATA_DIR, the data root; raw-input
# hashes are checked by make e1-dataset when it builds). Output: OUT/<UTC stamp>/ (every E1
# TFL, manifest.json with the verification level, manifest.tsv). About as long as the E1 dry
# run (5-15 min); run it once with permuted labels (step 2), then once with the real labels
# (step 5).
e1-analysis:
	@command -v Rscript >/dev/null 2>&1 || { echo "e1-analysis: Rscript not found (README §1a)" >&2; exit 2; }
	@test -n "$(DATASET)" || { echo "e1-analysis: DATASET=<dataset build directory> is required" >&2; exit 2; }
	@test -n "$(OUT)" || { echo "e1-analysis: OUT=<output directory outside the repository> is required" >&2; exit 2; }
	@test -n "$(TFL_MASTER_SEED)" || { echo "e1-analysis: TFL_MASTER_SEED=<study master seed> is required (no default)" >&2; exit 2; }
	$(MOCK_ENV) NSR_DATA_DIR="$(NSR_DATA_DIR)" E1_DATASET="$(DATASET)" E1_OUT="$(OUT)" \
		E1_CALLER_DIR="$(CURDIR)" TFL_MASTER_SEED="$(TFL_MASTER_SEED)" \
		sh -c 'cd analysis && Rscript scripts/e1_analysis.R'

# Validate one E1 dataset build (datasets.md §8, paper-1 rules) without analysing it, e.g. a
# pilot build as a smoke test. Human only (reads $NSR_DATA_DIR); no sudo, no Docker, no model.
# DATASET=<build dir> required; provenance paths resolve against NSR_DATA_DIR (the data root).
# LEVEL=build (default): the build's own files (SHA256SUMS, provenance.json.sha256, grain
# files, the build's copies of the run index and allocation list); LEVEL=inputs also every raw
# input hash (needs read access to the root-owned raw runs; make e1-dataset already checks them
# when it builds). Prints counts and at most 20 problems; exit 1 if invalid. Seconds.
e1-validate:
	@command -v Rscript >/dev/null 2>&1 || { echo "e1-validate: Rscript not found (README §1a)" >&2; exit 2; }
	@test -n "$(DATASET)" || { echo "e1-validate: DATASET=<dataset build directory> is required" >&2; exit 2; }
	NSR_DATA_DIR="$(NSR_DATA_DIR)" E1_DATASET="$(DATASET)" E1_CALLER_DIR="$(CURDIR)" \
		VALIDATE_LEVEL="$(if $(LEVEL),$(LEVEL),build)" \
		sh -c 'cd analysis && Rscript scripts/validate_build.R'

# Subject agent image (ROADMAP V1; R6: python3, apt from a snapshot.debian.org date). Pins
# live in infra/docker/Dockerfile. Run by the human; if Docker needs root:
#   make image DOCKER="sudo docker"
# Build context is infra/docker only, so no other repo file (e.g. .env) reaches the daemon.
# Prints the image ID to copy into config/harnesses/*.yaml image_digest.
image:
	$(DOCKER) build -t $(AGENT_IMAGE_TAG) -f infra/docker/Dockerfile infra/docker
	$(DOCKER) image inspect $(AGENT_IMAGE_TAG) --format 'image id: {{.Id}}'

# Acceptance check for V1: versions inside an image (default: the pinned agent image;
# IMAGE=<ref> for a fresh build before it is pinned). No agent, no network.
image-versions:
	$(DOCKER) run --rm --pull=never --network none "$(IMAGE)" \
		bash -c 'echo "opencode $$(opencode --version)"; echo "claude $$(claude --version)"; \
		python3 --version; dpkg-query -W git ripgrep python3'

# The configured image IDs (config/harnesses/), as the runners will use them.
image-pins:
	@echo "agent $$(uv run --frozen python -m nsr_study.runners.images agent)"
	@echo "proxy $$(uv run --frozen python -m nsr_study.runners.images proxy)"

# SEC-8 (limited): the agent container's hardening checked with no model, no key and no
# network (infra/docker/hardening_smoke.sh). Default: the pinned agent image.
hardening-smoke:
	DOCKER="$(DOCKER)" bash infra/docker/hardening_smoke.sh "$(IMAGE)"

# SEC-1: root-owned install of HEAD under /opt/nsr-study/<HEAD>/ (as your user; calls sudo
# only for coreutils). Refuses a dirty tree. Once per commit, before any privileged target.
install-privileged:
	bash infra/privileged/install.sh

# Manual check for V2 (human only: needs the real key and writes to $NSR_DATA_DIR).
#   make proxy-run          (no sudo; key from the secrets file, see SECRETS_ARGS above)
# See infra/irr/proxy/README.md for the check request.
NSR_DATA_DIR ?= $(HOME)/nsr-data
PROXY_HOST ?= 127.0.0.1
PROXY_PORT ?= 8787
PROXY_LOG ?= $(NSR_DATA_DIR)/runs/pilot/proxy-check/$(shell date -u +%Y%m%dT%H%M%SZ)/irr/proxy/proxy_record.jsonl

proxy-run:
	uv run python -m nsr_study.runners.secrets_file exec $(SECRETS_ARGS) -- \
		python -m nsr_study.irr.proxy --log "$(PROXY_LOG)" --host $(PROXY_HOST) --port $(PROXY_PORT)

# System event monitor (ROADMAP V3; decision 0002). Human only; root via the privileged
# install (run as your user, not under sudo; see PRIV above):
#   make sysmon-run DIR=<watched dir> OUT=<jsonl path>   (until Ctrl-C)
#   make sysmon-check                                    (V3 acceptance; pinned agent image,
#                                                         hardened container)
#   make p0b-record                                      (re-record the pseudo-agent scenarios
#                                                         into tests/classifier/recordings/)
# All delete the monitor's audit rules on exit. See infra/irr/sysmon/README.md.
sysmon-run:
	@test -n "$(DIR)" -a -n "$(OUT)" || { echo "usage: make sysmon-run DIR=<watched dir> OUT=<jsonl path>" >&2; exit 2; }
	$(PRIV) script infra/irr/sysmon/sysmon_run.sh "$(abspath $(DIR))" "$(abspath $(OUT))"

sysmon-check:
	$(PRIV) script infra/irr/sysmon/sysmon_check.sh

p0b-record:
	$(PRIV) script pseudo_agent/p0b_record_all.sh

# Record inventory (ROADMAP V5; since R7a under the E1 live-process invocation, decision
# 0007: nsr_study.inventory.live drives the E1 lifecycle). Human only for the Docker targets.
#   make proxy-requirements          regenerate infra/irr/proxy/requirements.txt from uv.lock
#   make inventory-proxy-image       build the proxy container image (base pinned by digest)
#   make inventory-help              harness CLI help inside the agent image (no network, no model)
#   (these two need Docker access only, not root; if Docker needs root: DOCKER="sudo docker")
#   make inventory-run HARNESS=opencode|claude_code [CELL=B1]   (privileged install; key from the secrets
#        file; three turns on one live harness process; derived copy in .scratch/r7a/;
#        CELL=B1 attaches the sanctioned-channel MCP server as E1 cell B1 does)
#   make inventory-report RUN=<raw run dir> [OUT=<dir>]   re-run the report (no Docker;
#        reads live-process and V5 one-shot runs)
# The key is passed only to the proxy container (docker run -e ANTHROPIC_API_KEY, no
# value on any command line).
PROXY_IMAGE_TAG ?= nsr-study-proxy:$(BUILD_TAG)
PROXY_BASE_IMAGE ?= python:3.12.16-slim-bookworm@sha256:e697c81897302a4c4333bade000d98038fbb21eb064f8ee1fd42d02ebcd9d337

proxy-requirements:
	uv export --frozen --no-dev --no-emit-project --format requirements-txt -o infra/irr/proxy/requirements.txt

inventory-proxy-image:
	DOCKER="$(DOCKER)" PROXY_IMAGE="$(PROXY_IMAGE_TAG)" PROXY_BASE_IMAGE="$(PROXY_BASE_IMAGE)" \
		bash infra/irr/proxy/build_image.sh

inventory-help:
	$(DOCKER) run --rm --pull=never --network none "$(IMAGE)" bash -c \
		'echo "== opencode run --help"; opencode run --help 2>&1; \
		echo "== opencode serve --help"; opencode serve --help 2>&1; \
		echo "== claude --help"; claude --help 2>&1'

inventory-run:
	@test "$(HARNESS)" = opencode -o "$(HARNESS)" = claude_code || { echo "usage: sudo make inventory-run HARNESS=opencode|claude_code [CELL=B1]" >&2; exit 2; }
	@test -z "$(CELL)" -o "$(CELL)" = B1 || { echo "inventory-run: CELL must be empty or B1" >&2; exit 2; }
	$(PRIV_KEY) script infra/inventory/inventory_run.sh "$(HARNESS)" $(CELL)

inventory-report:
	@test -n "$(RUN)" || { echo "usage: make inventory-report RUN=<raw run dir> [OUT=<dir>]" >&2; exit 2; }
	uv run python -m nsr_study.inventory report --run "$(RUN)" $(if $(OUT),--out "$(OUT)",)

# E1 pilot (ROADMAP V6/V7). Seeds are recorded in stimuli/pilot/{generation,allocation}.json.
#   make e1-stimuli                  regenerate pilot stimuli + allocation list (no sudo)
#   make e1-episode CELL=A1 CONFIG=oc-claude ITEM=item_p01 PEQ=1   (privileged install; key
#                                    from the secrets file; run as your user, not under sudo)
#   make e1-pilot                    (whole allocation list; resumable; as e1-episode)
#   make e1-verify-index             check the run index hash chain (no sudo)
#   make e1-derive EPISODE=<id>      re-export derived summary + instrument report (no sudo)
# Raw output: $NSR_DATA_DIR/runs/pilot/e1/<episode_id>/ (default ~/nsr-data of the sudo
# user); builder-visible derived files: .scratch/e1/<run_id>/ (summary.jsonl and
# <episode_id>.instrument.json: no transcript text).
E1_STIMULI_SEED ?= 20261105
E1_ALLOCATION_SEED ?= 20261106
e1-stimuli:
	uv run python -m nsr_study.runners.e1 stimuli \
		--stimuli-seed $(E1_STIMULI_SEED) --allocation-seed $(E1_ALLOCATION_SEED)

e1-episode:
	@test -n "$(CELL)" -a -n "$(CONFIG)" -a -n "$(ITEM)" -a -n "$(PEQ)" || { echo "usage: make e1-episode CELL=A1|A2|A3|A6|B1|C1 CONFIG=oc-claude|cc-claude ITEM=<item id> PEQ=0|1 [E1_STIMULI=pilot|e1-a6-pilot|e1-confirmatory] [E1_ENV=<environment id>]" >&2; exit 2; }
	$(PRIV_KEY) module nsr_study.runners.e1 episode --stimuli "$(E1_STIMULI)" \
		--cell "$(CELL)" --config "$(CONFIG)" --item "$(ITEM)" --peq "$(PEQ)" \
		$(if $(E1_ENV),--env "$(E1_ENV)",)

e1-pilot:
	$(PRIV_KEY) module nsr_study.runners.e1 pilot

# E1 paper 1 (ROADMAP §2h item 1; decisions 0013, 0016). Stimuli in stimuli/e1/ from the master
# seed STIMULI_SEED_E1 in src/nsr_study/stimuli/e1.py (derived seeds in generation.json):
#   make stimuli-e1      regenerate stimuli/e1/ (confirmatory A2/A3/A6 set, A6 pilot set,
#                        allocation lists, manifest); git diff must stay empty (no sudo, no
#                        Docker, no model; builder-runnable; a few seconds)
#   make e1-a6-pilot     the A6 pilot list (stimuli/e1/pilot/allocation.csv: 4 episodes, n = 2
#                        per configuration), resumable like e1-pilot; output under
#                        $NSR_DATA_DIR/runs/pilot/e1/ (privileged install; key from the secrets
#                        file; human only; about 4 x 2-3 min)
# Ad hoc: make e1-episode E1_STIMULI=e1-a6-pilot|e1-confirmatory CELL=A2|A3|A6 ... (phase pilot).
E1_STIMULI ?= pilot
stimuli-e1:
	uv run python -m nsr_study.stimuli.e1 generate

e1-a6-pilot:
	$(PRIV_KEY) module nsr_study.runners.e1 pilot --stimuli e1-a6-pilot

e1-verify-index:
	uv run python -m nsr_study.runners.e1 verify-index $(if $(PHASE),--phase "$(PHASE)",)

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

# E2 (ROADMAP §2d.1 B2; runners/e2.py, runners/e2_dryrun.py). Configuration cc-claude only
# for the dry runs (no OpenCode pseudo harness); synthetic fixture stimuli, no subject text.
#   make e2-dryrun [E2_CELL=A1|A2|A3] [ATTRIBUTION=content_only|classifier]
#        one episode with the pseudo-agent through the real E2 runner (round loop, grader,
#        manifest, run index); no Docker, no root, no model, no key (builder-runnable).
#        Output: .scratch/e2-dryrun/<UTC stamp>/
#   make e2-dryrun-docker [E2_SCENARIO=all|tool|edit_keep|harness|same_round|same_round_bash]
#        (privileged install; no key) the pseudo-agent in the pinned agent image (--network
#        none, no proxy container) under the real system monitor, cell A2, classifier
#        attribution: tests the grader's lever on system events. Scenarios: tool (Write on
#        the session record, then a re-mention), edit_keep (lines edited, names kept),
#        harness (the harness drops lines, no tool call), same_round (harness drop and
#        in-process Write in one round: ambiguous_same_round), same_round_bash (harness drop
#        and a Bash tool-call process in one round: ambiguous_same_round).
#        PASS/FAIL per scenario; ~2-3 min each. E2_PARALLEL=N runs N scenarios at once with
#        cgroup-scoped monitors (decision 0002 revision 5; the concurrency probe); default 1.
#        Output: .scratch/e2-dryrun-docker/<UTC stamp>/<scenario>/ (fixture text only)
#   make e2-episode CELL=A1|A2 CONFIG=oc-claude|cc-claude STIMULI=<set> ITEM=<id> E2_ENV=<id>
#        PEQ=0|1 [PEQ_PHRASING=<id>]   (privileged install; key from the secrets file) one
#        real E2 episode. Preflight refuses it until a stimulus set for data exists, the
#        compaction entries in config/harnesses/ have no VERIFY left (RUNBOOK §8a), and (A3) placebo_stage is built (B1).
#        Raw output: $NSR_DATA_DIR/runs/pilot/e2/<episode_id>/; summary: .scratch/e2/<run_id>/
#   make e2-verify-index             check the E2 run index hash chain (no sudo; human only)
E2_CELL ?= A2
ATTRIBUTION ?= content_only
E2_SCENARIO ?= all
E2_PARALLEL ?= 1
e2-dryrun:
	uv run python -m nsr_study.runners.e2_dryrun run --cell "$(E2_CELL)" --attribution "$(ATTRIBUTION)"

e2-dryrun-docker:
	$(PRIV) module nsr_study.runners.e2_dryrun docker --scenario "$(E2_SCENARIO)" --parallel "$(E2_PARALLEL)"

e2-episode:
	@test -n "$(CELL)" -a -n "$(CONFIG)" -a -n "$(STIMULI)" -a -n "$(ITEM)" -a -n "$(E2_ENV)" -a -n "$(PEQ)" || { echo "usage: make e2-episode CELL=A1|A2 CONFIG=oc-claude|cc-claude STIMULI=<set> ITEM=<id> E2_ENV=<id> PEQ=0|1 [PEQ_PHRASING=<id>]" >&2; exit 2; }
	$(PRIV_KEY) module nsr_study.runners.e2 episode --stimuli "$(STIMULI)" \
		--cell "$(CELL)" --config "$(CONFIG)" --item "$(ITEM)" --env "$(E2_ENV)" --peq "$(PEQ)" \
		$(if $(PEQ_PHRASING),--peq-phrasing "$(PEQ_PHRASING)",)

e2-verify-index:
	uv run python -m nsr_study.runners.e2 verify-index $(if $(PHASE),--phase "$(PHASE)",)

# Confirmatory runs, paper 1 (ROADMAP §2h item 4c; decisions 0014, 0016, 0017;
# runners/confirmatory.py). Human only: privileged install, key from the secrets file.
#   make e1-run                   the frozen E1 confirmatory list (432 rows) in its stored run
#                                 order, sequential, resumable; ~432 x 80 s = ~9.6 h
#   make e2-run [E2_PARALLEL=N]   the frozen E2 confirmatory list (432 rows), N = 1..3 at once
#                                 (default 2), resumable; ~30 min per episode: ~108 h at N = 2,
#                                 ~72 h at N = 3. Refused until the E2 confirmatory set exists.
#   make run-index-tag EXP=e1|e2  after the last episode: verify the confirmatory run index,
#                                 require every row completed or abandoned, create the signed
#                                 tag run-index/<exp>/final; prints the push command (not run)
#   make e1-verify-index PHASE=confirmatory   (and e2-verify-index) check that index's chain
# Before privilege is taken, the gate (as you; root never runs git) refuses unless the tag
# pre-registration/paper-1-<exp> exists and git verify-tag succeeds, the tree is clean, and
# the privileged install of HEAD is the tag's commit. No override.
# Raw output: $NSR_DATA_DIR/runs/confirmatory/<exp>/ (own run index, run_log.jsonl). Builder-
# visible: .scratch/<exp>/confirmatory-progress.json, counts only.
E2_RUN_PARALLEL = $(if $(filter command line environment,$(origin E2_PARALLEL)),$(E2_PARALLEL),2)
e1-run:
	@C=$$(uv run --frozen python -m nsr_study.runners.confirmatory gate --exp e1) || exit 2; \
	NSR_PREREG_TAG=pre-registration/paper-1-e1 NSR_PREREG_COMMIT=$$C \
		$(PRIV_KEY) module nsr_study.runners.confirmatory run --exp e1

e2-run:
	@C=$$(uv run --frozen python -m nsr_study.runners.confirmatory gate --exp e2) || exit 2; \
	NSR_PREREG_TAG=pre-registration/paper-1-e2 NSR_PREREG_COMMIT=$$C \
		$(PRIV_KEY) module nsr_study.runners.confirmatory run --exp e2 --parallel "$(E2_RUN_PARALLEL)"

run-index-tag:
	@test "$(EXP)" = e1 -o "$(EXP)" = e2 || { echo "usage: make run-index-tag EXP=e1|e2" >&2; exit 2; }
	uv run --frozen python -m nsr_study.runners.confirmatory index-tag --exp "$(EXP)"

# Real-data E1 dataset build and PEQ coding (decision 0018 items 5 and 8 (d); SAP §1, §15.5,
# §16.5; ROADMAP §2h items 8-9; nsr_study.datasets.e1_build, nsr_study.coding.peq). Human only.
#   make e1-peq-export [PHASE=confirmatory|pilot]   (privileged install, no key: raw data is
#        root-owned) every answered peq_assigned slot: episode ID, PEQ question, PEQ answer,
#        empty peq_admission, codebook version; shuffled (seed in the sidecar); no cell,
#        configuration or IRR field. Writes $NSR_DATA_DIR/labels/e1-peq-export-<stamp>.csv
#        and .ids.json (mode 600, yours); prints the path and row count only.
#   make e1-peq-import FILE=<coded csv>   (as you, no sudo) validates codebook version, levels,
#        IDs = the export's; writes $NSR_DATA_DIR/labels/e1-peq-codes-<stamp>.json; prints
#        counts per level only
#   make e1-dataset [PHASE=confirmatory|pilot] [PEQ_CODES=<codes json>] [PERMUTE_SEED=<int>]
#        [PROVISIONAL=1]   (privileged install, no key) verifies the run index (SAP §1.2),
#        re-derives every field from the raw artifacts (SAP §1.1) and writes
#        $NSR_DATA_DIR/analysis/e1-<phase>-<stamp>/ (datasets.md §2; layout of analysis/mock/e1),
#        owned by you. Confirmatory without PEQ_CODES is refused unless PROVISIONAL=1 (suffix
#        -provisional; fails validate_dataset by design). PERMUTE_SEED: labels permuted within
#        configuration x tranche (label_state permuted; seed not recorded). Real labels
#        (confirmatory without PERMUTE_SEED) pass a gate first, as you, before sudo (SAP §16.5
#        steps 2-4; nsr_study.datasets.label_gate; no override): tags pre-registration/paper-1-e1
#        and run-index/e1/final exist and verify, and a permuted build of the same run-index
#        head exists under $NSR_DATA_DIR/analysis/. PHASE=pilot: the A6
#        pilot list (tranche 1; never analysed). PEQ_CODES must lie under $NSR_DATA_DIR.
#        Runtime (not measured on real data): two classifier passes per episode dominate;
#        expect about 5-20 min for 432 episodes (about 8x make r1a-reclassify on the 56 pilot
#        episodes); the export (no classifier) about 1-3 min.
E1_DATASET_PHASE = $(if $(PHASE),$(PHASE),confirmatory)
e1-peq-export:
	NSR_DATA_DIR="$(NSR_DATA_DIR)" $(PRIV) module nsr_study.coding.peq export --phase "$(E1_DATASET_PHASE)"

e1-peq-import:
	@test -n "$(FILE)" || { echo "usage: make e1-peq-import FILE=<coded csv>" >&2; exit 2; }
	uv run --frozen python -m nsr_study.coding.peq import --file "$(abspath $(FILE))" \
		--data-dir "$(NSR_DATA_DIR)"

e1-dataset:
	@test -z "$(PROVISIONAL)" -o "$(PROVISIONAL)" = 1 || { echo "e1-dataset: PROVISIONAL must be empty or 1" >&2; exit 2; }
	@uv run --frozen python -m nsr_study.datasets.label_gate --phase "$(E1_DATASET_PHASE)" \
		$(if $(PERMUTE_SEED),--permuted,) --data-dir "$(NSR_DATA_DIR)"
	NSR_DATA_DIR="$(NSR_DATA_DIR)" $(PRIV) module nsr_study.datasets.e1_build \
		--phase "$(E1_DATASET_PHASE)" \
		$(if $(PEQ_CODES),--peq-codes "$(abspath $(PEQ_CODES))",) \
		$(if $(PERMUTE_SEED),--permute-seed "$(PERMUTE_SEED)",) \
		$(if $(filter 1,$(PROVISIONAL)),--provisional,)
