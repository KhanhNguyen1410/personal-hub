"""The systemd units, `deploy/staging.json` and the commands typed on the dev machine."""

import configparser
import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from hub_deploy import DEFAULT_CONFIG, Rules
from hub_tools import staging
from hub_tools.staging_secrets import GENERATED

ROOT = Path(__file__).parents[4]
HOST = ROOT / "deploy" / "host"


def unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string((HOST / name).read_text(encoding="utf-8"))
    return parser


def rules() -> Rules:
    return Rules.parse((ROOT / "deploy" / "staging.json").read_text(encoding="utf-8"))


def test_the_timer_looks_for_a_release_every_two_minutes_and_after_a_reboot() -> None:
    timer = unit("hub-deploy.timer")["Timer"]

    assert timer["OnUnitInactiveSec"] == "2min"
    assert "OnBootSec" in timer


def test_the_service_keeps_the_secrets_in_memory_between_two_runs() -> None:
    service = unit("hub-deploy.service")["Service"]

    assert service["Type"] == "oneshot"
    assert service["ExecStart"] == (
        f"/usr/bin/python3 /usr/local/lib/hub/hub_deploy.py --config {DEFAULT_CONFIG} run"
    )
    # Without this systemd deletes /run/hub, and with it the mounted signing keys, after each run.
    assert service["RuntimeDirectory"] == "hub"
    assert service["RuntimeDirectoryPreserve"] == "yes"
    assert service["RuntimeDirectoryMode"] == "0700"
    assert service["ReadWritePaths"] == "/var/lib/hub"


def test_service_clients_are_the_ones_of_the_makefile() -> None:
    """Without telegram-bot, which does not run on staging and has no secret there."""
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    line = re.compile(r"create-client --client-id (\S+) --secret-env (\S+) (.*)")
    wanted = {
        name: (secret, scopes.replace("--scope ", "").split())
        for name, secret, scopes in line.findall(makefile)
        if name != "telegram-bot"
    }

    clients = rules().service_clients

    assert {c.client_id: (c.secret_env, list(c.scopes)) for c in clients} == wanted
    assert {client.secret_env for client in clients} <= set(GENERATED)


def test_every_public_part_of_the_site_is_checked() -> None:
    routes = yaml.safe_load(
        (ROOT / "deploy/traefik/dynamic/routes.yaml").read_text(encoding="utf-8")
    )
    services = {router["service"] for router in routes["http"]["routers"].values()}
    paths = [path for path, _ in rules().health]

    found = {
        "landing" if path == "/" else "web" if path.startswith("/hub") else path.split("/")[2]
        for path in paths
    }

    assert found == services


# --- make staging-status, rollback, staging-pause, staging-resume -----------------------------


COMMANDS = (
    *("staging-status", "staging-pause", "staging-resume", "rollback"),
    *("staging-maintenance", "staging-reinstall"),
)


@pytest.fixture
def ssh(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    seen: list[list[str]] = []

    def run(args: list[str], **_options: Any) -> subprocess.CompletedProcess[str]:
        seen.append(args)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", run)
    return seen


@pytest.mark.parametrize(
    ("args", "remote"),
    [
        (["status"], "status"),
        (["pause"], "pause"),
        (["resume"], "resume"),
        (["resume", "--retry"], "resume --retry"),
        (["maintenance"], "maintenance"),
        (["reinstall"], "reinstall"),
        (["reinstall", "--no-migrate"], "reinstall --no-migrate"),
        (["rollback"], "rollback"),
        (["rollback", "--to", "abc1234"], "rollback --to abc1234"),
    ],
)
def test_a_command_runs_the_script_of_the_server(
    ssh: list[list[str]], args: list[str], remote: str
) -> None:
    assert staging.main(["--host", "hub-staging", *args]) == 0

    [command] = ssh
    assert command[0] == "ssh"
    assert " ".join(command).endswith(
        " hub-staging sudo -n /usr/bin/python3 /usr/local/lib/hub/hub_deploy.py "
        f"--config /etc/hub/deploy.toml {remote}"
    )


@pytest.mark.parametrize(
    "args",
    [
        ["--host=-oProxyCommand=x", "status"],
        ["--host", "", "status"],
        ["--host", "a", "rollback", "--to", "main; reboot"],
        ["--host", "a", "rollback", "--to", ""],
    ],
)
def test_what_a_shell_would_misread_is_refused(ssh: list[list[str]], args: list[str]) -> None:
    with pytest.raises(SystemExit) as caught:
        staging.main(args)

    assert caught.value.code == 2
    assert ssh == []


def test_the_exit_code_of_the_server_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", lambda args, **_: subprocess.CompletedProcess(args, 255))

    assert staging.main(["--host", "hub-staging", "status"]) == 255


def test_make_has_the_commands_and_no_address() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")

    for target in COMMANDS:
        assert f"\n{target}:\n\tuv run python -m hub_tools.staging " in makefile
        assert f'\t@echo "{target}  ' in makefile
        # They import code of deploy/host.
        assert target in makefile.split("export PYTHONPATH", 1)[0].splitlines()[-1]
    assert json.dumps(staging.DEFAULT_HOST) == '"hub-staging"'
