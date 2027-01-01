# Every recipe is a single command without shell syntax; logic belongs in hub_tools.
.DEFAULT_GOAL := help
.PHONY: web-check web-dev web-shots ansible-check server-bootstrap server-apply vm-up vm-down vm-check help setup lint format types imports coverage coverage-part coverage-merge check check-static test test-unit build up down db-provision db-reset smoke dev-keys rotate-keys seed-dev-user seed-service-clients enroll-mfa reset-mfa age-key staging-secrets staging-recipients staging-config staging-status staging-pause staging-resume staging-maintenance staging-reinstall rollback backup-pull restore-drill restore orphan-files telegram-smoke morning-plan temporal-history engine-smoke e2e-up e2e engine-ui trading-candles backtest backtest-golden trading-signal trading-inspect trading-scan trading-resolve e2e-seed-trading grafana alert-test autopilot pull-images obs-up obs-smoke paper-smoke obs-down obs-logs

COMPOSE := docker compose --env-file .env -f deploy/compose/compose.yaml
# The overlay of the `observability` profile. Commands that stop or build everything always load it;
# otherwise its containers and volumes would be left behind.
OBSERVABILITY_FILE := deploy/compose/observability.yaml
COMPOSE_ALL := $(COMPOSE) -f $(OBSERVABILITY_FILE)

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
	@echo "check      lint, types, imports, ansible-check, coverage and the web checks"
	@echo "check-static  the part of check that runs no Python test (its own CI job)"
	@echo "coverage-part  half of the tests, for CI (part=ops|rest); coverage-merge judges both halves"
	@echo "ansible-check  ansible-lint and a syntax check of deploy/ansible"
	@echo "server-bootstrap  first contact with a new server: create the admin account (ip=<public address>)"
	@echo "server-apply  provision the staging server (ip=<public address> only until SSH works over Tailscale)"
	@echo "vm-up      start a throwaway Ubuntu server on this computer (docs/runbooks/vm.md)"
	@echo "vm-check   provision it, then check it from outside"
	@echo "vm-down    stop and delete it"
	@echo "web-check  biome, tsc and vitest for the web workspaces"
	@echo "web-dev    Vite dev server for the Hub SPA (proxies /api to the gateway)"
	@echo "web-shots  screenshots of the Hub with sample data, to compare with docs/design"
	@echo "test       run tests (s=<package> for one package)"
	@echo "test-unit  run tests that need no Docker"
	@echo "build      build the service images"
	@echo "up         start the Compose stack (profile=\"web learning engine telegram\" for more services)"
	@echo "           profiles: web (SPA, landing), learning, engine (Temporal + UI), e2e (demo),"
	@echo "           observability (logs, traces, metrics, Grafana)"
	@echo "down       stop the stack, keeping data"
	@echo "db-provision  create missing roles and schemas, update passwords"
	@echo "db-reset   stop the stack and DELETE its data"
	@echo "smoke      test the running stack"
	@echo "dev-keys   create the first JWT signing key if there is none"
	@echo "rotate-keys  add a JWT signing key and restart core (see docs/runbooks/rotate-jwt-keys.md)"
	@echo "e2e-up     start the stack with the fake demo service (registry.e2e.yaml)"
	@echo "e2e        run Playwright against the running stack (after e2e-up and seed-dev-user)"
	@echo "enroll-mfa  set up 2FA for a user (user=<name>): QR code, then recovery codes"
	@echo "reset-mfa  remove the 2FA device of a user (user=<name>)"
	@echo "age-key    create your private age key, which opens the staging secrets"
	@echo "staging-secrets  generate the missing staging secrets into deploy/secrets, encrypted"
	@echo "           (rotate=\"<name> ...\" renews some, enter=<name> asks for one; docs/runbooks/rotate-secrets.md)"
	@echo "staging-recipients  encrypt them for the keys now in .sops.yaml"
	@echo "staging-config  print the Compose configuration of staging, with placeholders for the secrets"
	@echo "staging-status  what runs on staging and what failed (host=<ssh name>, default hub-staging)"
	@echo "rollback   go back to an earlier release on staging and pause updates (to=<commit>, default: the one before)"
	@echo "staging-pause  stop installing new releases on staging"
	@echo "staging-resume  install them again (retry=1 also tries the failed ones again)"
	@echo "staging-maintenance  before a restore: stop everything on staging but Postgres, no deploy, no backup"
	@echo "staging-reinstall  after a restore: migrate, start the current release, end the maintenance"
	@echo "           (migrate=no when the backup is newer than the current release, as after a rollback)"
	@echo "backup-pull  copy the backups of the server to ~/personal-hub-backups (host=<ssh name>)"
	@echo "restore-drill  restore a backup into a throwaway Postgres and compare it (backup=<file>, default: newest)"
	@echo "restore    REPLACE the data of an environment (env=<name> backup=<file> [host=ssh://<user>@<server>])"
	@echo "orphan-files  list uploaded files without a row (env=<name> [host=...]; delete=1 deletes them)"
	@echo "seed-dev-user  create or reset the dev user from HUB_DEV_USERNAME/PASSWORD"
	@echo "seed-service-clients  register the workers and telegram-bot with their .env secrets"
	@echo "telegram-smoke  send a real approval to Telegram (id=<uuid> sends it again)"
	@echo "engine-smoke    P3 acceptance on a stack with profile engine (stops containers)"
	@echo "morning-plan    start the morning-plan workflow now (ttl=<seconds> for its approval)"
	@echo "temporal-history  save a finished workflow's history (wf=<id> out=<file.json>)"
	@echo "trading-signal  hand-made signal, still approved (symbol=BTCUSDT side=buy)"
	@echo "trading-inspect  equity and positions of the paper account as JSON (worker)"
	@echo "trading-resolve  close an unknown trade the account holds nothing of (id=<trade id> reason=\"...\" [without_pnl=1])"
	@echo "trading-scan  start a scan now (worker)"
	@echo "e2e-seed-trading  write the fixed journal rows the trading e2e test reads"
	@echo "trading-candles  download 15m candles (symbol=BTCUSDT start=2026-11-01 end=2026-12-01 out=<file.csv>)"
	@echo "backtest   run a strategy over a candle file (strategy=rsi_trend file=<file.csv>)"
	@echo "backtest-golden  regenerate the golden backtest reports (review the diff!)"
	@echo "grafana    where Grafana is and how to log in"
	@echo "alert-test  send a test alert to Telegram (docs/runbooks/alerts.md)"
	@echo "pull-images  get the images that are not built here, and try again when a registry fails"
	@echo "obs-up     P5 smoke stack with a fake exchange, its own Compose project (make down first)"
	@echo "obs-smoke  P5 acceptance on it: alert, log, trace (via=telegram: the real alert bot)"
	@echo "paper-smoke  P4b acceptance on it: signal, approval, position, SL/TP, kill switch"
	@echo "obs-down   stop the smoke stack and delete its data"
	@echo "obs-logs   last log lines of the smoke stack's worker, Alertmanager and Loki"
	@echo "autopilot  run approved tasks unattended (p=p5 [jobs=\"task-06 task-07\"], docs/runbooks/autopilot.md)"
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
	uv run mypy $(wildcard libs tools services deploy/host)

imports:
	uv run lint-imports

# LEARN: --group ops cài thêm Ansible vào .venv; `uv sync` thường không kéo theo nhóm này.
ANSIBLE := uv run --group ops
ansible-check server-bootstrap server-apply vm-check: export ANSIBLE_CONFIG := deploy/ansible/ansible.cfg
ansible-check:
	$(ANSIBLE) ansible-lint --offline --config-file deploy/ansible/.ansible-lint.yaml deploy/ansible deploy/host/playbooks
	$(ANSIBLE) ansible-playbook -i deploy/ansible/inventories/staging --syntax-check deploy/ansible/bootstrap.yaml deploy/ansible/site.yaml deploy/host/playbooks/restart_service.yaml

# Both ask for passwords and keys, and say what to do next (docs/runbooks/deploy-staging.md).
server-bootstrap:
	$(ANSIBLE) ansible-playbook -i deploy/ansible/inventories/staging deploy/ansible/bootstrap.yaml -e ansible_user=root -e "ansible_host=$(or $(ip),$(error give the public address of the server as ip=<address>))"

server-apply:
	$(ANSIBLE) ansible-playbook -i deploy/ansible/inventories/staging deploy/ansible/site.yaml --ask-become-pass --diff $(if $(ip),-e "ansible_host=$(ip)",)

# A virtual server (docs/runbooks/vm.md): needs QEMU, KVM and sudo once. Never part of `check`.
vm-up:
	uv run python -m hub_tools.vm up

vm-down:
	uv run python -m hub_tools.vm down

vm-check:
	$(ANSIBLE) pytest -m vm tools/hub_tools/tests/vm

coverage:
	uv run pytest --cov --cov-report=json:coverage.json --cov-report=
	uv run python -m hub_tools.coverage_gate coverage.json

# CI runs the tests on two machines. OPS_TESTS deploy and restore for real: a few slow tests that
# take as long as all the others together.
OPS_TESTS := tools/hub_tools/tests/integration
coverage-part: export COVERAGE_FILE := .coverage.$(part)
coverage-part:
	uv run pytest --cov --cov-report= $(if $(filter ops,$(part)),$(OPS_TESTS),$(if $(filter rest,$(part)),--ignore=$(OPS_TESTS),$(error part must be ops or rest)))

coverage-merge:
	uv run coverage combine
	uv run coverage json -o coverage.json
	uv run python -m hub_tools.coverage_gate coverage.json

check: lint types imports ansible-check coverage web-check

# `make check` without the Python tests.
check-static: lint types imports ansible-check web-check

test:
	uv run pytest $(TEST_PATHS)

test-unit:
	uv run pytest -m "not integration and not smoke and not vm" $(TEST_PATHS)

build:
	$(COMPOSE_ALL) --profile "*" build

# core sends alerts to telegram-bot only when that profile runs (see compose: DNS cost).
up: export HUB_CORE_TELEGRAM_URL := $(if $(filter telegram,$(profile)),http://telegram-bot:8000,)
up:
	uv run python -m hub_tools.certs
	uv run python -m core.adapters.cli ensure-keys --dir var/keys/core
	uv run python -m hub_tools.alert_secrets $(profile)
	uv run python -m hub_tools.monitoring_targets $(profile)
	$(COMPOSE) $(if $(filter observability,$(profile)),-f $(OBSERVABILITY_FILE),) $(foreach p,$(profile),--profile $(p)) up -d --wait

down:
	$(COMPOSE_ALL) --profile "*" down

# `up` first, so the container picks up new variables from .env. The script is the init script:
# the whole deploy/compose/postgres directory is mounted there.
db-provision:
	$(COMPOSE) up -d --wait --no-recreate postgres
	$(COMPOSE) exec -T -w /docker-entrypoint-initdb.d postgres bash provision-db.sh

db-reset:
	$(COMPOSE_ALL) --profile "*" down --volumes

smoke:
	uv run pytest -m smoke --ignore=services/learning/tests/smoke/test_engine.py --ignore=services/trading/tests/smoke/test_observability.py --ignore=services/trading/tests/smoke/test_paper_round_trip.py

# P3 acceptance (needs profile engine): kills the worker, stops Temporal, races decisions.
engine-smoke:
	uv run pytest services/learning/tests/smoke/test_engine.py -m smoke

dev-keys:
	uv run python -m core.adapters.cli ensure-keys --dir var/keys/core

rotate-keys:
	uv run python -m core.adapters.cli rotate-keys --dir var/keys/core
	$(COMPOSE) restart core

# Runs inside the container: it has the database settings, and the credentials come from its env.
seed-dev-user:
	$(COMPOSE) exec -T core python -m core.adapters.cli create-user --username-env HUB_DEV_USERNAME --password-env HUB_DEV_PASSWORD --scope hub:read --scope learning:read --scope learning:write --scope approval:read --scope approval:decide --scope trading:read --scope trading:execute --scope trading:kill --scope ops:read

# Interactive (no -T): shows a QR code and waits for the code from the phone. Docs: runbooks/mfa.md.
enroll-mfa:
	$(COMPOSE) exec core python -m core.adapters.cli enroll-mfa --username "$(user)"

# Lost phone and no recovery code left: removes the device and logs out every session.
reset-mfa:
	$(COMPOSE) exec core python -m core.adapters.cli reset-mfa --username "$(user)"

# Secrets of staging (ADR-007). None of these prints a value or writes one to disk unencrypted.
age-key:
	uv run python -m hub_tools.age_key

staging-secrets:
	uv run python -m hub_tools.staging_secrets $(if $(rotate),--rotate $(rotate),) $(if $(enter),--enter "$(enter)",)

staging-recipients:
	uv run python -m hub_tools.staging_secrets --update-recipients

# Backups (docs/runbooks/restore.md). The tools share code with the script that runs on the server.
backup-pull restore-drill restore orphan-files staging-config staging-status staging-pause staging-resume staging-maintenance staging-reinstall rollback: export PYTHONPATH := deploy/host
backup-pull:
	uv run python -m hub_tools.backup_pull --host "$(host)"

restore-drill:
	uv run python -m hub_tools.restore_drill $(if $(backup),--backup "$(backup)",)

restore:
	uv run python -m hub_tools.restore $(if $(env),--env "$(env)",) $(if $(backup),--backup "$(backup)",) $(if $(host),--host "$(host)",)

orphan-files:
	uv run python -m hub_tools.orphan_files $(if $(env),--env "$(env)",) $(if $(host),--host "$(host)",) $(if $(delete),--delete,)

# Staging (docs/runbooks/deploy-staging.md). They run hub_deploy.py on the server over SSH.
staging-config:
	uv run python -m hub_tools.staging_config

staging-status:
	uv run python -m hub_tools.staging $(if $(host),--host "$(host)",) status

staging-pause:
	uv run python -m hub_tools.staging $(if $(host),--host "$(host)",) pause

staging-resume:
	uv run python -m hub_tools.staging $(if $(host),--host "$(host)",) resume $(if $(retry),--retry,)

staging-maintenance:
	uv run python -m hub_tools.staging $(if $(host),--host "$(host)",) maintenance

staging-reinstall:
	uv run python -m hub_tools.staging $(if $(host),--host "$(host)",) reinstall $(if $(filter no,$(migrate)),--no-migrate,)

rollback:
	uv run python -m hub_tools.staging $(if $(host),--host "$(host)",) rollback $(if $(to),--to "$(to)",)

# Same pattern: secrets come from core's env (HUB_SERVICE_SECRET_*, generated by `make setup`).
seed-service-clients:
	$(COMPOSE) exec -T core python -m core.adapters.cli create-client --client-id learning-worker --secret-env HUB_SERVICE_SECRET_LEARNING_WORKER --scope approval:create --scope approval:read --scope notify:send
	$(COMPOSE) exec -T core python -m core.adapters.cli create-client --client-id trading-worker --secret-env HUB_SERVICE_SECRET_TRADING_WORKER --scope approval:create --scope approval:read --scope notify:send
	$(COMPOSE) exec -T core python -m core.adapters.cli create-client --client-id ops-worker --secret-env HUB_SERVICE_SECRET_OPS_WORKER --scope approval:create --scope approval:read --scope notify:send
	$(COMPOSE) exec -T core python -m core.adapters.cli create-client --client-id telegram-bot --secret-env HUB_SERVICE_SECRET_TELEGRAM_BOT --scope approval:read --scope approval:decide --scope trading:kill

# Real Telegram round trip (after `make up profile="... telegram"`): an approval with a 120 s TTL;
# `make telegram-smoke id=<uuid>` sends its message again, to press a stale button.
telegram-smoke:
	$(COMPOSE) exec -T core python -m core.adapters.cli request-approval --title "Thử Telegram (P3)" --ttl-seconds 120 $(if $(id),--resend $(id),)

# Start the morning plan now (worker of profile engine); ttl=<seconds> shortens its approval.
morning-plan:
	$(COMPOSE) exec -T $(if $(ttl),-e HUB_LEARNING_MORNING_APPROVAL_TTL_SECONDS=$(ttl),) learning-worker python -m learning.adapters.temporal.cli run-now

# Save the history of a finished workflow for replay tests: wf=<workflow id> out=<file.json>.
temporal-history:
	uv run python -m hub_tools.temporal_history --wf "$(wf)" --out "$(out)"

# Target-specific variable: only this recipe (and `docker compose` it starts) sees it.
e2e-up: export HUB_REGISTRY_FILE := registry.e2e.yaml
e2e-up:
	uv run python -m hub_tools.certs
	uv run python -m core.adapters.cli ensure-keys --dir var/keys/core
	$(COMPOSE) --profile web --profile learning --profile trading --profile ops --profile e2e up -d --wait

web-check:
	npm run lint --workspaces --if-present
	npm run typecheck --workspaces --if-present
	npm run test:coverage --workspaces --if-present

web-dev:
	npm run dev -w web

e2e:
	npm run e2e -w web

# Screenshots for docs/design/shots: sample data, no stack needed.
web-shots:
	npm run shots -w web

# Fixed journal rows for web/e2e/trading.spec.ts, written as `trading_svc`: no exchange, no worker.
e2e-seed-trading:
	$(COMPOSE) cp web/e2e/fixtures/trading.sql postgres:/tmp/e2e-trading.sql
	$(COMPOSE) exec -T postgres psql --username trading_svc --dbname hub --set ON_ERROR_STOP=1 --file /tmp/e2e-trading.sql

# Local: the UI is published on 127.0.0.1 by the `engine` profile. Production publishes nothing.
engine-ui:
	@echo "local: http://127.0.0.1:8233 (after make up profile=engine; HUB_TEMPORAL_UI_PORT)"
	@echo "production: ssh -N -L 8233:127.0.0.1:8233 <vps>, then open http://127.0.0.1:8233"

grafana:
	@echo "http://127.0.0.1:13000 (after make up profile=\"... observability\"; HUB_GRAFANA_PORT)"
	@echo "user admin, password HUB_GRAFANA_ADMIN_PASSWORD in .env (generated by make setup)"

# Inside the container: Alertmanager publishes no port.
alert-test:
	$(COMPOSE_ALL) exec -T alertmanager amtool alert add alertname=ManualTest service=hub severity=warning --annotation=summary="Test alert from make alert-test" --annotation=dashboard_url=http://127.0.0.1:13000/d/hub-overview --alertmanager.url=http://127.0.0.1:9093

pull-images:
	uv run python -m hub_tools.pull_images

# P5 acceptance, on Compose project `personal-hub-obs`: fake exchange, fake keys (hub_tools.obs_stack).
obs-up:
	uv run python -m hub_tools.obs_stack up

obs-smoke:
	uv run python -m hub_tools.obs_stack smoke --via $(or $(via),hub)

paper-smoke:
	uv run python -m hub_tools.obs_stack paper-smoke

obs-down:
	uv run python -m hub_tools.obs_stack down

obs-logs:
	uv run python -m hub_tools.obs_stack logs

# One fresh Claude session per file in docs/autopilot/<p>/; waits out usage limits, never pushes.
autopilot:
	uv run python -m hub_tools.autopilot docs/autopilot/$(p) $(jobs)

# Public Bybit mainnet klines, no key. Writes <out> and <out>.instrument.json.
trading-candles:
	uv run python -m trading.adapters.temporal.cli download-candles --symbol "$(symbol)" --start "$(start)" --end "$(end)" --out "$(out)"

# Needs the worker (profile trading-worker) running: it holds the database and Temporal addresses.
# trading-signal still goes through the risk gate and the approval; nothing is placed unapproved.
trading-signal:
	$(COMPOSE) exec -T trading-worker python -m trading.adapters.temporal.cli force-signal --symbol "$(symbol)" --side "$(side)"

trading-inspect:
	$(COMPOSE) exec -T trading-worker python -m trading.adapters.temporal.cli inspect

# Refuses while the paper account still has a position or an unfinished entry order (see the runbook).
trading-resolve:
	$(COMPOSE) exec -T trading-worker python -m trading.adapters.temporal.cli resolve-trade --trade-id "$(id)" --reason "$(reason)" $(if $(without_pnl),--without-pnl,)

trading-scan:
	$(COMPOSE) exec -T trading-worker python -m trading.adapters.temporal.cli scan-now

backtest:
	uv run python -m trading.adapters.temporal.cli backtest --strategy "$(strategy)" --file "$(file)"

# WATCH: đổi quy tắc mô phỏng thì chạy lại và giải thích diff của file golden trong commit.
GOLDEN_CSV := services/trading/tests/fixtures/candles/BTCUSDT_15m_2026-11.csv
GOLDEN_DIR := services/trading/tests/fixtures/golden
backtest-golden:
	uv run python -m trading.adapters.temporal.cli backtest --strategy rsi_trend --file $(GOLDEN_CSV) --json-out $(GOLDEN_DIR)/BTCUSDT_15m_2026-11_rsi_trend.json
	uv run python -m trading.adapters.temporal.cli backtest --strategy breakout_retest --file $(GOLDEN_CSV) --json-out $(GOLDEN_DIR)/BTCUSDT_15m_2026-11_breakout_retest.json
