# Every recipe is a single command without shell syntax; logic belongs in hub_tools.
.DEFAULT_GOAL := help
.PHONY: web-check web-dev help setup lint format types imports coverage check test test-unit build up down db-provision db-reset smoke dev-keys rotate-keys seed-dev-user e2e-up e2e engine-ui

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
	@echo "check      lint, types, imports, coverage and the web checks"
	@echo "web-check  biome, tsc and vitest for the web workspaces"
	@echo "web-dev    Vite dev server for the Hub SPA (proxies /api to the gateway)"
	@echo "test       run tests (s=<package> for one package)"
	@echo "test-unit  run tests that need no Docker"
	@echo "build      build the service images"
	@echo "up         start the Compose stack (profile=\"web learning engine\" for more services)"
	@echo "           profiles: web (SPA, landing), learning, engine (Temporal + UI), e2e (demo)"
	@echo "down       stop the stack, keeping data"
	@echo "db-provision  create missing roles and schemas, update passwords"
	@echo "db-reset   stop the stack and DELETE its data"
	@echo "smoke      test the running stack"
	@echo "dev-keys   create the first JWT signing key if there is none"
	@echo "rotate-keys  add a JWT signing key and restart core (see docs/runbooks/rotate-jwt-keys.md)"
	@echo "e2e-up     start the stack with the fake demo service (registry.e2e.yaml)"
	@echo "e2e        run Playwright against the running stack (after e2e-up and seed-dev-user)"
	@echo "seed-dev-user  create or reset the dev user from HUB_DEV_USERNAME/PASSWORD"
	@echo "engine-ui  where the Temporal UI is (local port, or the SSH tunnel in production)"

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

check: lint types imports coverage web-check

test:
	uv run pytest $(TEST_PATHS)

test-unit:
	uv run pytest -m "not integration and not smoke" $(TEST_PATHS)

build:
	$(COMPOSE) --profile "*" build

up:
	uv run python -m hub_tools.certs
	uv run python -m core.adapters.cli ensure-keys --dir var/keys/core
	$(COMPOSE) $(foreach p,$(profile),--profile $(p)) up -d --wait

down:
	$(COMPOSE) --profile "*" down

# `up` first, so the container picks up new variables from .env. The script is the init script:
# the whole deploy/compose/postgres directory is mounted there.
db-provision:
	$(COMPOSE) up -d --wait postgres
	$(COMPOSE) exec -T -w /docker-entrypoint-initdb.d postgres bash provision-db.sh

db-reset:
	$(COMPOSE) --profile "*" down --volumes

smoke:
	uv run pytest -m smoke

dev-keys:
	uv run python -m core.adapters.cli ensure-keys --dir var/keys/core

rotate-keys:
	uv run python -m core.adapters.cli rotate-keys --dir var/keys/core
	$(COMPOSE) restart core

# Runs inside the container: it has the database settings, and the credentials come from its env.
seed-dev-user:
	$(COMPOSE) exec -T core python -m core.adapters.cli create-user --username-env HUB_DEV_USERNAME --password-env HUB_DEV_PASSWORD --scope hub:read --scope learning:read --scope learning:write

# Target-specific variable: only this recipe (and `docker compose` it starts) sees it.
e2e-up: export HUB_REGISTRY_FILE := registry.e2e.yaml
e2e-up:
	uv run python -m hub_tools.certs
	uv run python -m core.adapters.cli ensure-keys --dir var/keys/core
	$(COMPOSE) --profile web --profile learning --profile e2e up -d --wait

web-check:
	npm run lint --workspaces --if-present
	npm run typecheck --workspaces --if-present
	npm run test:coverage --workspaces --if-present

web-dev:
	npm run dev -w web

e2e:
	npm run e2e -w web

# Local: the UI is published on 127.0.0.1 by the `engine` profile. Production publishes nothing.
engine-ui:
	@echo "local: http://127.0.0.1:8233 (after make up profile=engine; HUB_TEMPORAL_UI_PORT)"
	@echo "production: ssh -N -L 8233:127.0.0.1:8233 <vps>, then open http://127.0.0.1:8233"
