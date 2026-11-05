.PHONY: test lint typecheck check image image-versions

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
