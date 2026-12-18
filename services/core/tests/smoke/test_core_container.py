"""`core` and its migration job, as Compose runs them."""

import json
import subprocess

import pytest

pytestmark = pytest.mark.smoke

COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "deploy/compose/compose.yaml"]
READY_PROBE = (
    "import urllib.request as u; r = u.urlopen('http://127.0.0.1:8000/health/ready', timeout=3); "
    "print(r.status)"
)
COMMAND_TIMEOUT_SECONDS = 60


def compose(*args: str) -> str:
    done = subprocess.run(  # fixed argv, no shell
        [*COMPOSE, *args],
        capture_output=True,
        text=True,
        check=True,
        timeout=COMMAND_TIMEOUT_SECONDS,
    )
    return done.stdout


def test_core_is_healthy_and_ready() -> None:
    assert compose("exec", "-T", "core", "python", "-c", READY_PROBE).strip() == "200"


def test_migration_job_exited_with_zero() -> None:
    rows = [json.loads(line) for line in compose("ps", "--all", "--format", "json").splitlines()]
    migrate = next(row for row in rows if row["Service"] == "core-migrate")

    assert (migrate["State"], migrate["ExitCode"]) == ("exited", 0)
