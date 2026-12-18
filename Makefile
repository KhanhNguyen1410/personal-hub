# Every recipe is a single command without shell syntax; logic belongs in hub_tools.
.DEFAULT_GOAL := help
.PHONY: help setup lint format types imports coverage check test test-unit build up down db-provision db-reset smoke

COMPOSE := docker compose --env-file .env -f deploy/compose/compose.yaml

# `make test s=<package>` limits pytest to one package.
ifdef s
TEST_PATHS := $(wildcard libs/$(s) tools/$(s) services/$(s))
ifeq ($(strip $(TEST_PATHS)),)
$(error unknown package: $(s))
endif
endif

help:
	@echo "setup      install dependencies, create .env and git hooks"
	@echo "lint       check style and formatting"
	@echo "format     fix style and formatting"
	@echo "types      run mypy"
	@echo "imports    check import boundaries"
	@echo "coverage   run tests and enforce coverage thresholds"
	@echo "check      lint, types, imports and coverage"
	@echo "test       run tests (s=<package> for one package)"
	@echo "test-unit  run tests that need no Docker"
	@echo "build      build the service images"
	@echo "up         start the Compose stack (profile=<name> for more services)"
	@echo "down       stop the stack, keeping data"
	@echo "db-provision  create missing roles and schemas, update passwords"
	@echo "db-reset   stop the stack and DELETE its data"
	@echo "smoke      test the running stack"

setup:
	uv sync
	uv run python -m hub_tools.env_file
	uv run pre-commit install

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

build:
	$(COMPOSE) build

up:
	uv run python -m hub_tools.certs
	$(COMPOSE) $(foreach p,$(profile),--profile $(p)) up -d --wait

down:
	$(COMPOSE) down

# `up` first, so the container picks up new variables from .env.
db-provision:
	$(COMPOSE) up -d --wait postgres
	$(COMPOSE) exec -T postgres bash provision-db.sh

db-reset:
	$(COMPOSE) down --volumes

smoke:
	uv run pytest -m smoke
