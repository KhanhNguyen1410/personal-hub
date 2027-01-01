"""The machine of `make vm-up`, provisioned with the real playbooks, for the tests in tests/vm."""

import json
import os
import secrets
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from hub_tools import vm
from hub_tools.vm import Machine

ANSIBLE: Final = Path(__file__).parents[5] / "deploy" / "ansible"
ADMIN: Final = "ops"
PLAYBOOK_SECONDS: Final = 1200
SSH_SECONDS: Final = 180
RESTART_SECONDS: Final = 180


@dataclass(frozen=True, slots=True, kw_only=True)
class Server:
    machine: Machine
    password: str
    variables: Path

    def ssh(self, command: str, *, user: str = ADMIN) -> subprocess.CompletedProcess[str]:
        target = ["-p", str(vm.SSH_PORT), f"{user}@127.0.0.1", command]
        return subprocess.run(
            ["ssh", *self.machine.ssh_options(), "-o", "ConnectTimeout=10", *target],
            input=f"{self.password}\n",
            capture_output=True,
            text=True,
            check=False,
            timeout=SSH_SECONDS,
        )

    def sudo(self, command: str) -> str:
        result = self.ssh(f"sudo -S -p '' {command}")
        assert result.returncode == 0, result.stderr
        return result.stdout

    def play(self, name: str, *args: str) -> str:
        inventory = ["-i", str(ANSIBLE / "inventories/vm"), "-e", f"@{self.variables}"]
        result = subprocess.run(
            ["ansible-playbook", *inventory, *args, str(ANSIBLE / name)],
            env={**os.environ, "ANSIBLE_CONFIG": str(ANSIBLE / "ansible.cfg")},
            capture_output=True,
            text=True,
            check=False,
            timeout=PLAYBOOK_SECONDS,
        )
        assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-2000:]
        return result.stdout

    def reboot(self) -> None:
        """Returns when SSH answers again."""
        ask = "cat /proc/sys/kernel/random/boot_id"
        boot = self.ssh(ask).stdout
        self.ssh("sudo -S -p '' systemctl reboot")
        deadline = time.monotonic() + RESTART_SECONDS
        while self.ssh(ask).stdout in {"", boot}:
            assert time.monotonic() < deadline, "the machine did not come back"
            time.sleep(2)


def variables_of(machine: Machine) -> Path:
    """Kept in the folder of the machine, so that `make vm-check` can be repeated."""
    path = machine.directory / "ansible.json"
    if not path.exists():
        password = secrets.token_urlsafe(24)
        values = {
            "base_admin_key_file": str(machine.key.with_suffix(".pub")),
            "base_admin_password": password,
            "ansible_become_password": password,
            "ansible_ssh_common_args": " ".join(machine.ssh_options()),
            "firewall_admin_ssh_options": machine.ssh_options(),
        }
        path.touch(mode=0o600)
        path.write_text(json.dumps(values), encoding="utf-8")
    return path


def provision(machine: Machine) -> Server:
    """Bootstrap the machine if it is new, then play `site.yaml`."""
    variables = variables_of(machine)
    password = json.loads(variables.read_text(encoding="utf-8"))["base_admin_password"]
    server = Server(machine=machine, password=password, variables=variables)
    if server.ssh("true", user="root").returncode == 0:
        server.play("bootstrap.yaml", "-e", "ansible_user=root")
    server.play("site.yaml")
    return server
