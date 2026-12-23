"""Guards the CI steps that no local command would notice losing."""

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).parents[4]


def run_commands() -> list[str]:
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    return [step["run"] for step in workflow["jobs"]["check"]["steps"] if "run" in step]


def make_recipe(target: str) -> str:
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    body = makefile.split(f"\n{target}:", 1)[1]
    return body.split("\n\n", 1)[0]


def test_ci_reprovisions_the_running_stack_before_smoke_testing_it() -> None:
    commands = run_commands()
    # `profile=web` keeps the landing running, so unrouted paths answer 404 instead of 502.
    up = 'make up profile="web learning engine trading"'

    assert "make db-provision" in commands
    assert commands.index(up) < commands.index("make db-provision")
    assert commands.index("make db-provision") < commands.index("make smoke")


def test_ci_runs_the_engine_acceptance_without_telegram() -> None:
    commands = run_commands()
    up = next(command for command in commands if command.startswith("make up "))

    # The worker needs its client in core before a workflow asks for a token.
    assert commands.index("make seed-service-clients") < commands.index("make engine-smoke")
    assert commands.index(up) < commands.index("make engine-smoke")
    # No bot token in CI: the telegram profile must stay off.
    assert "telegram" not in up


def test_ci_starts_the_trading_api_but_never_the_worker_that_holds_the_exchange_key() -> None:
    commands = run_commands()
    ups = [command for command in commands if command.startswith("make up ")]

    assert ups == ['make up profile="web learning engine trading"']
    assert not any("trading-worker" in command for command in commands)
    assert "make trading-smoke" not in commands


def test_ci_seeds_the_trading_journal_before_the_browser_tests() -> None:
    commands = run_commands()

    assert commands.index("make e2e-up") < commands.index("make e2e-seed-trading")
    assert commands.index("make e2e-seed-trading") < commands.index("make e2e")


def test_the_e2e_stack_includes_the_trading_api() -> None:
    assert "--profile trading " in make_recipe("e2e-up")


def test_make_smoke_never_places_testnet_orders() -> None:
    # The round trip needs the worker and a real key: only `make trading-smoke` may run it.
    path = "services/trading/tests/smoke/test_testnet_round_trip.py"

    assert f"--ignore={path}" in make_recipe("smoke")
    assert path in make_recipe("trading-smoke")
