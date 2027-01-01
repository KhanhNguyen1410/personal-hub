"""What must stay true in deploy/ansible, read from the files: no server is needed for these."""

import re
import shlex
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml

from hub_tools.sops import SOPS_IMAGE
from hub_tools.staging import CONFIG, SCRIPT

ROOT = Path(__file__).parents[4]
ANSIBLE = ROOT / "deploy" / "ansible"
ROLES = ANSIBLE / "roles"
HOST = ROOT / "deploy" / "host"
ADDRESS = re.compile(
    r"\b\d{1,3}(?:\.\d{1,3}){3}\b|\b[0-9a-f]{1,4}(?::[0-9a-f]{0,4}){3,}", re.IGNORECASE
)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
CHECKSUM = re.compile(r"sha256:[0-9a-f]{64}")
NESTED = ("block", "rescue", "always", "tasks", "pre_tasks", "post_tasks", "handlers")


def load(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def walk(entries: Any) -> Iterator[dict[str, Any]]:
    """Every task in the order it runs, blocks included."""
    for entry in entries or []:
        yield entry
        for key in NESTED:
            yield from walk(entry.get(key))


def tasks(path: Path) -> list[dict[str, Any]]:
    return list(walk(load(path)))


def every_task() -> list[dict[str, Any]]:
    files = [*ROLES.glob("*/tasks/*.yaml"), *ROLES.glob("*/handlers/*.yaml")]
    return [
        task
        for path in [*files, ANSIBLE / "bootstrap.yaml", ANSIBLE / "site.yaml"]
        for task in tasks(path)
    ]


def position(found: list[dict[str, Any]], name: str) -> int:
    return [task.get("name") for task in found].index(name)


def test_inventory_has_no_ip_address_or_email() -> None:
    files = [path for path in (ANSIBLE / "inventories").rglob("*") if path.is_file()]

    assert files
    for path in files:
        text = path.read_text(encoding="utf-8")
        assert ADDRESS.findall(text) == [], path
        assert EMAIL.findall(text) == [], path


def test_the_staging_server_is_known_by_the_name_the_make_commands_use() -> None:
    hosts = load(ANSIBLE / "inventories/staging/hosts.yaml")["all"]["hosts"]

    assert list(hosts) == ["hub-staging"]
    assert "ansible_host" not in (hosts["hub-staging"] or {})


def test_public_ssh_closes_only_after_tailscale_was_proven() -> None:
    found = tasks(ROLES / "firewall/tasks/close_public_ssh.yaml")

    order = [
        "Log in through the admin network",
        "Refuse to close public SSH without that proof",
        "Reopen public SSH by itself unless somebody stops this timer",
        "Close public SSH",
        "Log in through the admin network again",
        "Refuse to keep public SSH closed without that proof",
        "Stop the timer that would reopen public SSH",
    ]
    assert [position(found, name) for name in order] == sorted(
        position(found, name) for name in order
    )
    proof = found[position(found, order[1])]["ansible.builtin.assert"]["that"]
    assert any("machine_id" in condition for condition in proof)
    assert any("firewall_admin_interface" in condition for condition in proof)


def test_public_ssh_is_closed_by_the_very_last_step() -> None:
    play = load(ANSIBLE / "site.yaml")[0]
    roles = [role["role"] for role in play["roles"]]

    # The firewall is up before Docker can publish anything.
    assert roles == ["base", "ssh", "tailscale", "firewall", "docker", "hub", "runner"]
    last = play["post_tasks"][-1]["ansible.builtin.import_role"]
    assert last == {"name": "firewall", "tasks_from": "close_public_ssh"}
    others = [path for path in ROLES.glob("*/tasks/*.yaml") if path.name != "close_public_ssh.yaml"]
    assert not any("public-ssh.off" in path.read_text(encoding="utf-8") for path in others)


def test_only_web_ports_are_open_and_docker_cannot_change_that() -> None:
    rules = (ROLES / "firewall/templates/hub-firewall.nft.j2").read_text(encoding="utf-8")

    assert rules.count("policy drop;") == 2
    assert "hook input" in rules
    assert "hook forward" in rules
    assert "flush ruleset" not in rules  # that would delete the rules of Docker
    assert "dport 22" not in rules  # public SSH lives in its own file, so it can be removed


def test_containers_cannot_open_connections_into_the_admin_network() -> None:
    rules = (ROLES / "firewall/templates/hub-firewall.nft.j2").read_text(encoding="utf-8")
    forward = [line.strip() for line in rules.split("chain forward", 1)[1].splitlines()]
    answers = forward.index("ct state established,related accept")

    for bridge in ("docker0", "br-*"):
        drop = f'iifname "{bridge}" oifname "{{{{ firewall_admin_interface }}}}" drop'
        assert drop in forward
        # After the answers to who came in from there, before anything a container may start.
        assert answers < forward.index(drop) < forward.index('iifname "docker0" accept')


def test_docker_does_not_start_without_the_firewall() -> None:
    drop_in = (ROLES / "docker/files/require-firewall.conf").read_text(encoding="utf-8")

    assert "Requires=hub-firewall.service" in drop_in
    assert "After=hub-firewall.service" in drop_in
    unit = (ROLES / "firewall/files/hub-firewall.service").read_text(encoding="utf-8")
    assert "Before=network-pre.target" in unit
    assert "ExecStop" not in unit


def test_every_download_is_checked() -> None:
    downloads = [task["ansible.builtin.get_url"] for task in every_task() if "get_url" in str(task)]
    defaults = "\n".join(p.read_text(encoding="utf-8") for p in ROLES.glob("*/defaults/main.yaml"))

    assert len(downloads) >= 4
    for download in downloads:
        assert "checksum" in download
        variable = re.search(r"\w+_checksum", download["checksum"])
        assert variable is not None
        assert re.search(rf'^{variable[0]}: "?sha256:[0-9a-f]{{64}}"?$', defaults, re.MULTILINE)


def test_the_server_has_the_same_sops_and_age_as_the_tools() -> None:
    defaults = load(ROLES / "hub/defaults/main.yaml")
    age = (ROOT / "deploy/docker/age.Dockerfile").read_text(encoding="utf-8")
    checksum = CHECKSUM.search(age.split("--checksum=", 1)[1])

    assert f":v{defaults['hub_sops_version']}-" in SOPS_IMAGE
    assert f"/v{defaults['hub_age_version']}/" in age
    assert checksum is not None
    assert defaults["hub_age_checksum"] == checksum[0]


def test_every_host_script_and_unit_is_installed() -> None:
    defaults = load(ROLES / "hub/defaults/main.yaml")
    runner = load(ROLES / "runner/defaults/main.yaml")

    installed = {*defaults["hub_scripts"], *defaults["hub_units"], *runner["runner_units"]}
    assert installed == {path.name for path in HOST.iterdir() if path.is_file()}
    timers = {path.name for path in HOST.glob("*.timer")}
    assert set(defaults["hub_timers"]) == timers


def test_the_private_key_is_made_once_and_never_read() -> None:
    found = tasks(ROLES / "hub/tasks/key.yaml")
    make = found[position(found, "Create the age key of this server")]["ansible.builtin.command"]

    assert make["creates"] == "/etc/hub/age.key"
    readers = [
        task
        for task in every_task()
        if "age.key" in str(task) and any(word in str(task) for word in ("slurp", "fetch", "cat "))
    ]
    assert readers == []


def test_the_server_may_hold_an_old_and_a_new_key() -> None:
    """While one key replaces the other (docs/runbooks/rotate-secrets.md)."""
    known = " ".join(load(ROLES / "hub/vars/main.yaml")["hub_keys_known"].split())
    shown = tasks(ROLES / "hub/tasks/key.yaml")[-1]["ansible.builtin.debug"]["msg"]

    # One public key per line. Compared as lines: the empty key of a new repository is in any text.
    assert "hub_recipients[hub_server_recipient] in hub_public_key.stdout_lines" in known
    assert shown == "{{ hub_public_key.stdout_lines }}"


def test_tasks_that_handle_a_secret_log_nothing() -> None:
    secret = re.compile(r"auth_key|_token\b|_chat_id\b|admin_password")
    about = {"name", "when", "register", "loop", *NESTED}
    handling = {
        task["name"]: task.get("no_log")
        for task in every_task()
        if not {"block", "tasks", "roles"} & task.keys()
        and secret.search(str({key: value for key, value in task.items() if key not in about}))
    }

    assert "Set the password for sudo" in handling
    assert "Hand over the auth key" in handling
    assert {name for name, hidden in handling.items() if hidden is not True} == set()
    # The answers to the questions are secrets too, whatever they are called.
    questions = [task for task in every_task() if "ansible.builtin.pause" in task]
    assert len(questions) == 2
    assert all(
        task["no_log"] and task["ansible.builtin.pause"]["echo"] is False for task in questions
    )
    stores = [
        task for task in every_task() if "hub_answer" in str(task.get("ansible.builtin.copy"))
    ]
    assert [task["no_log"] for task in stores] == [True]


def test_no_secret_has_a_value_in_the_repository() -> None:
    filled = re.compile(r"^\s*\w*(auth_key|token|password|chat_id)\w*:\s*\S", re.MULTILINE)
    for path in [*ROLES.glob("*/defaults/*.yaml"), *(ANSIBLE / "inventories").rglob("*.yaml")]:
        assert not filled.search(path.read_text(encoding="utf-8")), path


def test_the_admin_may_run_exactly_the_make_commands_without_a_password() -> None:
    template = (ROLES / "hub/templates/sudoers.j2").read_text(encoding="utf-8")
    run = re.search(r"{% set run = '(.*)' %}", template)
    assert run is not None
    text = template.replace("{{ run }}", run[1])
    rules = text.replace("\\\n", "").replace("\\,", ",")

    assert "NOPASSWD" in rules
    assert "ALL=(root) NOPASSWD: HUB_DEPLOY" in rules
    assert "NOPASSWD: ALL" not in rules
    assert "/usr/bin/python3" in rules
    assert "*" not in "".join(line for line in rules.splitlines() if not line.startswith("#"))
    alias = rules.split("HUB_DEPLOY = ", 1)[1].splitlines()[0]
    prefix = f"/usr/bin/python3 {SCRIPT} --config {CONFIG} "
    plain = {command.strip() for command in alias.split(", ") if "^" not in command}
    assert plain == {
        prefix + end
        for end in (
            *("status", "pause", "resume", "resume --retry", "rollback"),
            *("maintenance", "reinstall", "reinstall --no-migrate"),
        )
    }
    match = re.search(r"/usr/bin/python3 (\^.*\$)", rules)
    assert match is not None
    allowed = re.compile(match[1])
    prefix = f"{SCRIPT} --config {CONFIG} rollback"
    assert allowed.search(f"{prefix} --to 0123abc")
    assert not allowed.search(f"{prefix} --to 0123abc --config /tmp/mine.toml")
    assert not allowed.search(f"{SCRIPT} --config /tmp/mine.toml rollback --to 0123abc")


def test_ssh_accepts_only_the_key_of_the_admin() -> None:
    text = (ROLES / "ssh/templates/sshd.conf.j2").read_text(encoding="utf-8")
    settings = dict(line.split(" ", 1) for line in text.splitlines() if line and line[0] != "#")

    assert settings["PermitRootLogin"] == "no"
    assert settings["PasswordAuthentication"] == "no"
    assert settings["KbdInteractiveAuthentication"] == "no"
    assert settings["AuthenticationMethods"] == "publickey"
    assert settings["AllowUsers"] == "{{ base_admin_user }}"


def test_only_modules_that_come_with_ansible_core_are_used() -> None:
    # Another collection would be one more thing to pin, download and trust with root.
    collections = {
        key.rsplit(".", 1)[0] for task in every_task() for key in task if key.count(".") == 2
    }

    assert collections == {"ansible.builtin"}


@pytest.mark.parametrize("command", ["ansible-lint", "--syntax-check"])
def test_make_check_reads_the_playbooks(command: str) -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    recipe = makefile.split("\nansible-check:", 1)[1].split("\n\n", 1)[0]
    check = next(line for line in makefile.splitlines() if line.startswith("check:"))

    assert command in recipe
    assert "ansible-check" in shlex.split(check)


def test_the_firewall_file_is_readable_without_a_server() -> None:
    # A stray Jinja tag would only show up when the server loads the rules.
    rules = (ROLES / "firewall/templates/hub-firewall.nft.j2").read_text(encoding="utf-8")

    assert set(re.findall(r"{{ (\w+)", rules)) == {"firewall_admin_interface"}
