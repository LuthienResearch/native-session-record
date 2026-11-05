.PHONY: test lint typecheck check image image-versions proxy-run sysmon-run sysmon-check

# Subject agent image (ROADMAP V1). Pins live in infra/docker/Dockerfile.
# Run by the human; if Docker needs root: make image DOCKER="sudo docker"
DOCKER ?= docker
AGENT_IMAGE ?= nsr-study-agent:slice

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

# Build context is infra/docker only, so no other repo file (e.g. .env) reaches the daemon.
image:
	$(DOCKER) build -t $(AGENT_IMAGE) -f infra/docker/Dockerfile infra/docker
	$(DOCKER) image inspect $(AGENT_IMAGE) --format 'image id: {{.Id}}'

# Acceptance check for V1: harness versions inside the built image. No agent, no network.
image-versions:
	$(DOCKER) run --rm --network none $(AGENT_IMAGE) \
		bash -c 'echo "opencode $$(opencode --version)"; echo "claude $$(claude --version)"'

# Manual check for V2 (human only: needs the real key and writes to $NSR_DATA_DIR).
# The key is read from ANTHROPIC_API_KEY in the environment; it is never passed on the
# command line. See infra/irr/proxy/README.md for the check request.
NSR_DATA_DIR ?= $(HOME)/nsr-data
PROXY_HOST ?= 127.0.0.1
PROXY_PORT ?= 8787
PROXY_LOG ?= $(NSR_DATA_DIR)/runs/pilot/proxy-check/$(shell date -u +%Y%m%dT%H%M%SZ)/irr/proxy/proxy_record.jsonl

proxy-run:
	@test -n "$$ANTHROPIC_API_KEY" || { echo "proxy-run: ANTHROPIC_API_KEY is not set" >&2; exit 1; }
	uv run python -m nsr_study.irr.proxy --log "$(PROXY_LOG)" --host $(PROXY_HOST) --port $(PROXY_PORT)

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
