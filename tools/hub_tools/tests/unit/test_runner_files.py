"""The files that give `hub_runner` its place on the server, read without a server."""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

import pytest
import yaml

import hub_restart
import hub_runner
from hub_deploy import STATE, DockerHost, State, StateStore
from hub_restart import HubHost, restart
from ops.adapters.runner_socket import ANSWER_TIMEOUT_SECONDS
from ops.domain.playbooks import Playbook, RestartableService

ROOT: Final = Path(__file__).parents[4]
HOST: Final = ROOT / "deploy" / "host"
ROLE: Final = ROOT / "deploy" / "ansible" / "roles" / "runner"
APPROVAL: Final = "0b9f6c1e-6d6b-4c1e-9d54-3f1f0a7f2c11"
RESTART: Final = "/usr/local/lib/hub/hub_restart.py --config /etc/hub/deploy.toml"
# Each of them makes systemd set NoNewPrivileges for a service with a User= (systemd.exec(5)).
NO_NEW_PRIVILEGES: Final = frozenset(
    {
        *("NoNewPrivileges", "DynamicUser", "LockPersonality", "MemoryDenyWriteExecute"),
        *("PrivateDevices", "ProtectClock", "ProtectHostname", "ProtectKernelLogs"),
        *("ProtectKernelModules", "ProtectKernelTunables", "RestrictAddressFamilies"),
        *("RestrictFileSystems", "RestrictNamespaces", "RestrictRealtime", "RestrictSUIDSGID"),
        *("SystemCallArchitectures", "SystemCallFilter", "SystemCallLog"),
    }
)


def settings(name: str) -> dict[str, str]:
    lines = (HOST / name).read_text(encoding="utf-8").splitlines()
    pairs = [line.partition("=") for line in lines if "=" in line and not line.startswith("#")]
    return {key: value for key, _, value in pairs}


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def tasks() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = load(ROLE / "tasks" / "main.yaml")
    return found


def sudo_rule() -> str:
    lines = (ROLE / "templates" / "sudoers.j2").read_text(encoding="utf-8").splitlines()
    [rule] = [line for line in lines if line.startswith("hub-runner ")]
    return rule


def sudo_pattern() -> re.Pattern[str]:
    """The arguments that sudo accepts after the program."""
    _, _, arguments = sudo_rule().partition("NOPASSWD: /usr/bin/python3 ")
    assert arguments.startswith("^")
    assert arguments.endswith("$")
    return re.compile(arguments)


def test_every_layer_allows_the_same_services() -> None:
    services = {service.value for service in RestartableService}
    named = re.search(r"--service \(([a-z|-]+)\)", sudo_rule())
    compose = load(ROOT / "deploy" / "compose" / "compose.yaml")["services"]

    assert set(hub_runner.SERVICES) == services
    assert set(hub_restart.SERVICES) == services
    assert named is not None
    assert set(named[1].split("|")) == services
    assert services <= compose.keys()


def test_every_layer_knows_the_same_playbooks() -> None:
    files = {path.name for path in (HOST / "playbooks").iterdir()}

    assert set(hub_runner.PLAYBOOKS) == {playbook.value for playbook in Playbook}
    assert set(hub_runner.PLAYBOOKS.values()) == files


def test_sudoers_allow_one_command_shape() -> None:
    pattern = sudo_pattern()
    allowed = f"{RESTART} --service learning-worker --approval {APPROVAL}"

    assert sudo_rule().startswith("hub-runner ALL=(root) NOPASSWD: ")
    assert "*" not in sudo_rule()
    assert pattern.search(allowed)
    for other in (
        f"{allowed} --more",
        f"-c {allowed}",
        allowed.replace("deploy.toml", "deploy-toml"),
        allowed.replace("/etc/hub", "/tmp"),
        allowed.replace("learning-worker", "core"),
        allowed.replace(APPROVAL, APPROVAL.upper()),
        allowed.replace(APPROVAL, APPROVAL[:-1]),
        allowed.replace("hub_restart", "hub_deploy"),
    ):
        assert not pattern.search(other), other


def test_sudo_takes_no_environment_from_the_runner() -> None:
    """`hub_restart` runs as root with the PATH and the DOCKER_HOST that it finds."""
    text = (ROLE / "templates" / "sudoers.j2").read_text(encoding="utf-8")
    [_comment, *defaults, rule] = text.splitlines()

    assert defaults == [
        "Defaults:hub-runner env_reset, !setenv",
        'Defaults:hub-runner secure_path="/usr/sbin:/usr/bin:/sbin:/bin"',
    ]
    assert rule == sudo_rule()


def test_the_sudo_rule_is_checked_before_it_counts() -> None:
    [task] = [task for task in tasks() if "sudoers.j2" in str(task)]

    assert task["ansible.builtin.template"]["validate"] == "/usr/sbin/visudo -cf %s"
    assert task["ansible.builtin.template"]["mode"] == "0440"


def test_the_playbook_runs_the_one_command_that_sudo_allows() -> None:
    [play] = load(HOST / "playbooks" / "restart_service.yaml")
    [task] = play["tasks"]
    argv = task["ansible.builtin.command"]["argv"]
    values = {"{{ service }}": "trading-worker", "{{ approval_id }}": APPROVAL}
    command = [values.get(part, part) for part in argv]

    assert (play["hosts"], play["gather_facts"], play["become"]) == ("localhost", False, False)
    assert task["name"] == hub_runner.RESTART_TASK
    assert command[:3] == ["sudo", "-n", "/usr/bin/python3"]
    assert sudo_pattern().search(" ".join(command[3:]))


def test_the_runner_user_has_no_shell_and_no_docker_group() -> None:
    users = [task["ansible.builtin.user"] for task in tasks() if "ansible.builtin.user" in task]
    by_name = {user["name"]: user for user in users}

    assert by_name.keys() == {"hub-runner", "hub-app"}
    for user in users:
        assert user["shell"] == "/usr/sbin/nologin"
        assert user["create_home"] is False
        assert user["groups"] == []  # with `append` false: a group from elsewhere is taken away
        assert user.get("append", False) is False
    dockerfile = (ROOT / "deploy/docker/service.Dockerfile").read_text(encoding="utf-8")
    assert f"--uid {by_name['hub-app']['uid']} " in dockerfile


def test_the_runner_unit_can_still_use_sudo() -> None:
    service = settings("hub-runner@.service")

    assert not NO_NEW_PRIVILEGES & service.keys()
    assert service["User"] == "hub-runner"
    assert service["ProtectSystem"] == "strict"
    assert service["ReadWritePaths"] == "/var/lib/hub"  # `hub_restart` inherits this view


def test_the_unit_talks_through_the_socket_and_is_limited() -> None:
    service = settings("hub-runner@.service")

    assert (service["StandardInput"], service["StandardOutput"]) == ("socket", "socket")
    assert service["StandardError"] == "journal"
    assert service["ExecStart"].startswith("/opt/hub-runner/venv/bin/python ")
    assert service["ExecStart"].endswith(" /usr/local/lib/hub/hub_runner.py")
    assert service["Environment"].startswith("PATH=/opt/hub-runner/venv/bin:")
    # Ansible gives up first, then systemd, and `ops` waits longer than both.
    assert hub_runner.PLAY_SECONDS < int(service["RuntimeMaxSec"]) < ANSWER_TIMEOUT_SECONDS
    assert service["MemoryMax"] == "256M"


class CountingHost(HubHost):
    """The real steps, with an answer for every command, and the sum of what each may take."""

    longest: float = 0

    def wait(self, seconds: float) -> None:
        type(self).longest += seconds


def test_the_script_of_root_ends_before_anybody_gives_up_on_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cut off in the middle, it would lose the approval and give the lock back too early."""

    def run(_self: DockerHost, args: Sequence[str], *, timeout: int) -> str:
        CountingHost.longest += timeout
        return "t" if "psql" in args else "running 0"[: 7 if "ps" in args else None]

    monkeypatch.setattr(CountingHost, "longest", float(hub_restart.LOCK_WAIT_SECONDS))
    monkeypatch.setattr(DockerHost, "_run", run)
    (tmp_path / "backup.toml").write_text('project = "t"\n', encoding="utf-8")
    config = tmp_path / "deploy.toml"
    settings_of = f'state_dir = "{tmp_path}"\nbackup_config = "{tmp_path}/backup.toml"\n'
    config.write_text(settings_of, encoding="utf-8")
    installed = State(current="a" * 40, installed={"a" * 40: "sha256:" + "a" * 64})
    StateStore(tmp_path / STATE).save(installed)

    done = restart(
        CountingHost.from_config(config), service="learning-worker", approval_id=APPROVAL
    )

    assert done.status is hub_restart.Status.RESTARTED  # so every step was counted
    assert hub_restart.STOP_SECONDS < hub_restart.RESTART_SECONDS
    # Ansible itself needs a few seconds too.
    assert CountingHost.longest + 20 <= hub_runner.PLAY_SECONDS


def test_the_runner_reaches_no_network() -> None:
    assert settings("hub-runner@.service")["IPAddressDeny"] == "any"


def test_a_closed_door_stays_closed_when_the_playbook_runs_again() -> None:
    handler = load(ROLE / "handlers" / "main.yaml")[0]
    last = tasks()[-1]["ansible.builtin.systemd_service"]

    assert load(ROLE / "defaults" / "main.yaml")["runner_enabled"] is True
    # `bool`: the value of `-e runner_enabled=false` is a text, and a text is true.
    assert handler["when"] == "runner_enabled | bool"
    assert last["enabled"] == "{{ runner_enabled | bool }}"
    assert last["state"] == "{{ 'started' if runner_enabled | bool else 'stopped' }}"


def test_only_the_containers_may_open_the_socket_one_at_a_time() -> None:
    unit = settings("hub-runner.socket")

    assert unit["ListenStream"] == "/run/hub-runner/runner.sock"
    assert (unit["SocketUser"], unit["SocketMode"]) == ("hub-app", "0600")
    assert (unit["Accept"], unit["MaxConnections"]) == ("yes", "1")
    assert unit["WantedBy"] == "sockets.target"


def test_the_role_installs_every_file_of_the_runner() -> None:
    defaults = load(ROLE / "defaults" / "main.yaml")

    assert set(defaults["runner_units"]) == {path.name for path in HOST.glob("hub-runner*")}
    assert set(defaults["runner_playbooks"]) == set(hub_runner.PLAYBOOKS.values())


def test_every_runner_dependency_is_hashed() -> None:
    wanted = (ROLE / "files" / "requirements.in").read_text(encoding="utf-8").split()
    text = (ROLE / "files" / "requirements.txt").read_text(encoding="utf-8")
    entries = re.split(r"^(?=\w)", re.sub(r"(?m)^\s*#.*\n?", "", text), flags=re.MULTILINE)
    entries = [entry for entry in entries if entry.strip()]
    [pip] = [task["ansible.builtin.pip"] for task in tasks() if "ansible.builtin.pip" in task]

    assert {"ansible-core==2.21.7", "ansible-runner==2.4.3"} == set(wanted)
    assert set(wanted) <= {entry.split()[0] for entry in entries}
    assert all(re.match(r"[\w.-]+==\S+ \\\n\s+--hash=sha256:[0-9a-f]{64}", e) for e in entries)
    assert "--require-hashes" in pip["extra_args"]
    assert "--only-binary=:all:" in pip["extra_args"]
