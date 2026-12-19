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
    up = 'make up profile="web learning"'

    assert "make db-provision" in commands
    assert commands.index(up) < commands.index("make db-provision")
    assert commands.index("make db-provision") < commands.index("make smoke")
