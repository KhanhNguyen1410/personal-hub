"""Guards the CI steps that no local command would notice losing."""

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).parents[4]


def run_commands() -> list[str]:
    workflow = yaml.safe_load((REPO_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    return [step["run"] for step in workflow["jobs"]["check"]["steps"] if "run" in step]


def test_ci_reprovisions_the_running_stack_before_smoke_testing_it() -> None:
    commands = run_commands()
    # `profile=web` keeps the landing running, so unrouted paths answer 404 instead of 502.
    up = 'make up profile="web learning engine"'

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
