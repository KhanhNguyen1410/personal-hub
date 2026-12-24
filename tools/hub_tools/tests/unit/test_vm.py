"""The test machine without starting it: QEMU itself is only used by `make vm-check`."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

from hub_tools import vm
from hub_tools.vm import Machine, VmError

ROOT = Path(__file__).parents[4]


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(directory=tmp_path / "vm")


def test_missing_qemu_stops_with_the_commands_to_install_it(
    machine: Machine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PATH", "")

    with pytest.raises(VmError) as stopped:
        machine.up()

    message = str(stopped.value)
    assert "qemu-system-x86_64" in message
    assert "sudo apt-get install" in message
    assert 'usermod -aG kvm "$USER"' in message
    assert "docs/runbooks/vm.md" in message
    assert not machine.directory.exists()


def test_the_runbook_has_the_same_commands_as_the_hint() -> None:
    runbook = (ROOT / "docs/runbooks/vm.md").read_text(encoding="utf-8")

    for command in (*vm.INSTALL_COMMANDS, *vm.NETWORK_COMMANDS):
        assert command in runbook


def test_the_machine_has_three_gigabytes_and_listens_only_on_this_computer(
    machine: Machine,
) -> None:
    command = machine.command()

    assert command[command.index("-m") + 1] == "3072"
    forwards = [part for part in command if "hostfwd" in part]
    assert len(forwards) == 1
    assert forwards[0].count("hostfwd=") == 1
    assert "hostfwd=tcp:127.0.0.1:" in forwards[0]


def test_the_scanned_network_card_is_not_the_one_qemu_proxies(machine: Machine) -> None:
    cards = [part for part in machine.command() if part.startswith(("user,", "tap,"))]

    assert [card.split(",")[0] for card in cards] == ["user", "tap"]


def test_the_first_boot_gives_root_a_key_and_no_password(machine: Machine) -> None:
    text = machine.user_data("ssh-ed25519 AAAA test")

    assert text.startswith("#cloud-config\n")
    config = yaml.safe_load(text)
    assert config["disable_root"] is False
    assert config["users"] == [{"name": "root", "ssh_authorized_keys": ["ssh-ed25519 AAAA test"]}]
    assert config["ssh_pwauth"] is False


def test_the_network_card_names_match_the_inventory(machine: Machine) -> None:
    cards = yaml.safe_load(machine.network_config())["ethernets"]
    inventory = (ROOT / "deploy/ansible/inventories/vm/hosts.yaml").read_text(encoding="utf-8")

    variables = yaml.safe_load(inventory)["all"]["hosts"]["hub-vm"]
    assert variables["firewall_admin_interface"] in cards
    assert variables["ansible_port"] == vm.SSH_PORT
    assert cards["public0"]["addresses"] == [f"{vm.PUBLIC_ADDRESS}/24"]


def test_a_second_machine_is_not_started(machine: Machine) -> None:
    machine.directory.mkdir()
    process = subprocess.Popen(["sleep", "60", str(machine.disk)], stderr=subprocess.DEVNULL)
    process.kill()
    process.wait()
    machine.pid_file.write_text(f"{process.pid}\n", encoding="utf-8")

    assert machine.running_pid() is None  # a pid left by a crash is not a machine


def test_down_never_kills_a_process_that_is_not_the_machine(machine: Machine) -> None:
    machine.directory.mkdir()
    machine.pid_file.write_text(f"{os.getpid()}\n", encoding="utf-8")

    machine.down()

    assert not machine.directory.exists()


def test_down_stops_the_machine_and_keeps_the_downloaded_image(machine: Machine) -> None:
    machine.directory.mkdir()
    machine.base_image.write_bytes(b"image")
    # Stands in for QEMU: only the disk in its command line says that it is ours.
    process = subprocess.Popen(["tail", "-f", "/dev/null", str(machine.disk)])
    machine.disk.touch()
    machine.pid_file.write_text(f"{process.pid}\n", encoding="utf-8")

    machine.down()

    assert process.wait(timeout=5) != 0
    assert not machine.directory.exists()
    assert machine.base_image.exists()


def test_a_damaged_image_is_refused_and_not_kept(
    machine: Machine, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    source = tmp_path / "image"
    source.write_bytes(b"not the image")
    monkeypatch.setattr(vm, "IMAGE_URL", source.as_uri())

    with pytest.raises(VmError, match="checksum"):
        machine.download()

    assert not machine.base_image.exists()


def test_the_checks_on_the_machine_stay_out_of_every_normal_run() -> None:
    settings = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")

    assert "-m 'not smoke and not vm'" in settings
    assert '-m "not integration and not smoke and not vm"' in makefile
    check = next(line for line in makefile.splitlines() if line.startswith("check:"))
    assert "vm-check" not in check
    marked = (ROOT / "tools/hub_tools/tests/vm/test_provisioned_host.py").read_text("utf-8")
    assert "\npytestmark = pytest.mark.vm\n" in marked
