.PHONY: test lint typecheck check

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
