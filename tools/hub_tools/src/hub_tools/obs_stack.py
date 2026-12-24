"""The smoke stack (`make obs-up`, `obs-smoke`, `paper-smoke`, `obs-down`, `obs-logs`).

A Compose project of its own, with its own volumes, where `trading-worker` reads fake prices. The
dev database, its kill switch and the real exchange are never touched: `up` and both smokes read
the resolved Compose configuration first and stop unless every exchange address is the fake one.
"""

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from hub_tools import alert_secrets, monitoring_targets

PROJECT: Final = "personal-hub-obs"
DEV_PROJECT: Final = "personal-hub-dev"
PROFILES: Final = ("web", "learning", "engine", "trading", "trading-worker", "observability")
COMPOSE_FILES: Final = (
    "deploy/compose/compose.yaml",
    "deploy/compose/observability.yaml",
    "deploy/compose/obs-smoke.yaml",
)
SMOKE_TESTS: Final = {
    "smoke": "services/trading/tests/smoke/test_observability.py",
    "paper-smoke": "services/trading/tests/smoke/test_paper_round_trip.py",
}
FAKE_EXCHANGE_URL: Final = "http://bybit-fake:8080"
EXCHANGE_CLIENTS: Final = ("trading", "trading-worker")
FAKE_DIR: Final = Path("var/obs-smoke")
REAL_DIR: Final = Path("var/secrets")
# Not credentials of anything: the fake Bot API accepts them. Shaped like the
# real ones, so that the leak scan of stored logs and traces would catch them too.
FAKE_SECRETS: Final = {
    "alertmanager_bot_token": "123456789:ObsSmokeFakeAlertBotToken000000000",
    "alertmanager_chat_id": "424242",
}
PRIVATE: Final = 0o600
LOGGED_ON_FAILURE: Final = ("trading-worker", "alertmanager", "loki")


def compose_command(*args: str) -> list[str]:
    """`docker compose` for the smoke project only; `-p` beats the `name:` in the files."""
    files = [part for file in COMPOSE_FILES for part in ("-f", file)]
    profiles = [part for profile in PROFILES for part in ("--profile", profile)]
    return ["docker", "compose", "-p", PROJECT, "--env-file", ".env", *files, *profiles, *args]


def environment(via: str) -> dict[str, str]:
    """Shell variables of one run; they win over `.env`.

    Args:
        via: `hub` sends alerts to the fake Bot API; `telegram` uses the real alert bot.
    """
    real = via == "telegram"
    uid = str(os.getuid())
    return {
        # For `make seed-*`, which only `exec` into the running containers.
        "COMPOSE_PROJECT_NAME": PROJECT,
        # Relative to deploy/compose, as observability.yaml reads it.
        "HUB_ALERT_SECRETS_DIR": f"../../{REAL_DIR if real else FAKE_DIR}",
        "HUB_OBS_ALERTMANAGER_CONFIG": "alertmanager.yaml" if real else "alertmanager.smoke.yaml",
        # The secret files are 0600: their reader must run as their owner.
        "HUB_ALERTMANAGER_UID": uid,
    }


def write_fake_secrets(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, value in FAKE_SECRETS.items():
        path = directory / name
        path.touch(mode=PRIVATE)
        path.chmod(PRIVATE)
        path.write_text(value, encoding="utf-8")


def unsafe_settings(config: Mapping[str, Any], *, via: str, root: Path) -> list[str]:
    """What in the resolved configuration could reach something real; empty means safe.

    Args:
        config: `docker compose config --format json` of the smoke stack.
        via: `telegram` allows the real alert bot's files, and only those.
        root: The repository root.

    Returns:
        One sentence per problem. They name settings and paths, never a secret value.
    """
    problems = []
    if config.get("name") != PROJECT:
        problems.append(f"the Compose project is not {PROJECT}")
    for service in EXCHANGE_CLIENTS:
        env = config["services"].get(service, {}).get("environment", {})
        if env.get("HUB_TRADING_MARKET_BASE_URL") != FAKE_EXCHANGE_URL:
            problems.append(f"{service} does not use the fake exchange {FAKE_EXCHANGE_URL}")
    alert_dir = REAL_DIR if via == "telegram" else FAKE_DIR
    expected = {name: root / alert_dir / name for name in alert_secrets.FILES}
    for name, path in expected.items():
        if config["secrets"].get(name, {}).get("file") != str(path):
            problems.append(f"secret {name} is not read from {path}")
    return problems


def run(command: Sequence[str], env: Mapping[str, str]) -> int:
    """Run with `env` on top of this process's environment; returns the exit code."""
    done = subprocess.run(command, env={**os.environ, **env}, check=False)  # fixed argv, no shell
    return done.returncode


def running_containers(project: str) -> list[str]:
    label = f"label=com.docker.compose.project={project}"
    command = ["docker", "ps", "--quiet", "--filter", label]
    done = subprocess.run(command, capture_output=True, text=True, check=True)  # fixed argv
    return done.stdout.split()


def _resolved_config(env: Mapping[str, str]) -> dict[str, Any]:
    # WATCH: output có mật khẩu từ `.env`: chỉ đọc trong bộ nhớ, không bao giờ in ra.
    command = compose_command("config", "--format", "json")
    done = subprocess.run(  # fixed argv, no shell
        command, env={**os.environ, **env}, capture_output=True, text=True, check=True
    )
    config: dict[str, Any] = json.loads(done.stdout)
    return config


def _run_all(commands: Sequence[Sequence[str]], env: Mapping[str, str]) -> int:
    for command in commands:
        code = run(command, env)
        if code != 0:
            return code
    return 0


def _refusal(via: str, env: Mapping[str, str]) -> str | None:
    """Why this stack must not be started or tested now."""
    # Both stacks publish the same ports and use the same subnet.
    if running_containers(DEV_PROJECT):
        return f"The dev stack ({DEV_PROJECT}) is running: stop it with `make down` first."
    write_fake_secrets(FAKE_DIR)
    if via == "telegram" and alert_secrets.missing_files(REAL_DIR):
        return "The alert bot's files are missing: see docs/runbooks/alerts.md."
    problems = unsafe_settings(_resolved_config(env), via=via, root=Path.cwd())
    return "Refusing to start the worker:\n" + "\n".join(problems) if problems else None


def _up(env: Mapping[str, str]) -> int:
    monitoring_targets.main(PROFILES)
    python = [sys.executable, "-m"]
    return _run_all(
        [
            [*python, "hub_tools.certs"],
            [*python, "core.adapters.cli", "ensure-keys", "--dir", "var/keys/core"],
            compose_command("up", "-d", "--wait", "--build"),
            ["make", "seed-dev-user"],
            ["make", "seed-service-clients"],
        ],
        env,
    )


def _smoke(test_file: str, via: str, env: Mapping[str, str]) -> int:
    return _run_all(
        [
            # Takes the alert config of this run, whatever the stack was started with.
            compose_command("up", "-d", "--no-deps", "--wait", "alertmanager"),
            [sys.executable, "-m", "pytest", test_file, "-m", "smoke", "-v"],
        ],
        {**env, "TRADING_OBS_VIA": via},
    )


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("up", *SMOKE_TESTS, "down", "logs"))
    parser.add_argument("--via", choices=("hub", "telegram"), default="hub")
    args = parser.parse_args(argv)
    env = environment(args.via)
    if args.command == "down":
        # Its volumes are its own and hold only fake data.
        return run(compose_command("down", "--volumes", "--remove-orphans"), env)
    if args.command == "logs":
        return run(compose_command("logs", "--tail", "200", *LOGGED_ON_FAILURE), env)
    refusal = _refusal(args.via, env)
    if refusal is not None:
        sys.stderr.write(refusal + "\n")
        return 1
    if args.command == "up":
        return _up(env)
    return _smoke(SMOKE_TESTS[args.command], args.via, env)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
