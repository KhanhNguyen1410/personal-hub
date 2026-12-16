# Every recipe is a single command without shell syntax; logic belongs in hub_tools.
.DEFAULT_GOAL := help
.PHONY: help setup lint format types imports coverage check test test-unit

# `make test s=<package>` limits pytest to one package.
ifdef s
TEST_PATHS := $(wildcard libs/$(s) tools/$(s) services/$(s))
ifeq ($(strip $(TEST_PATHS)),)
$(error unknown package: $(s))
endif
endif

help:
	@echo "setup      install dependencies and create .env"
	@echo "lint       check style and formatting"
	@echo "format     fix style and formatting"
	@echo "types      run mypy"
	@echo "imports    check import boundaries"
	@echo "coverage   run tests and enforce coverage thresholds"
	@echo "check      lint, types, imports and coverage"
	@echo "test       run tests (s=<package> for one package)"
	@echo "test-unit  run tests that need no Docker"

setup:
	uv sync
	uv run python -m hub_tools.env_file

lint:
	uv run ruff check --output-format=concise .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

types:
	uv run mypy $(wildcard libs tools services)

imports:
	uv run lint-imports

coverage:
	uv run pytest --cov --cov-report=json:coverage.json --cov-report=
	uv run python -m hub_tools.coverage_gate coverage.json

check: lint types imports coverage

test:
	uv run pytest $(TEST_PATHS)

test-unit:
	uv run pytest -m "not integration and not smoke" $(TEST_PATHS)
