"""`make vm-check`: provision the machine of `make vm-up` and look at it from outside.

What a container cannot show: a real kernel with the real Docker, and a restart.
"""

import json
import os
import re
import secrets
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from hub_tools import vm
from hub_tools.port_scan import open_ports, parse_ports
from hub_tools.vm import Machine

pytestmark = pytest.mark.vm

ROOT = Path(__file__).parents[4]
ANSIBLE = ROOT / "deploy" / "ansible"
ADMIN = "ops"
PLAYBOOK_SECONDS = 1200
SSH_SECONDS = 180
RESTART_SECONDS = 180
WEB = {80, 443}
UNWANTED = 8081
IMAGE = "busybox:1.37.0"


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


def _variables(machine: Machine) -> Path:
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


@pytest.fixture(scope="module")
def server() -> Server:
    machine = Machine(directory=vm.default_directory())
    if machine.running_pid() is None:
        pytest.fail("no machine is running: `make vm-up` first (docs/runbooks/vm.md)")
    variables = _variables(machine)
    password = json.loads(variables.read_text(encoding="utf-8"))["base_admin_password"]
    server = Server(machine=machine, password=password, variables=variables)
    if server.ssh("true", user="root").returncode == 0:
        server.play("bootstrap.yaml", "-e", "ansible_user=root")
    server.play("site.yaml")
    return server


@pytest.fixture(scope="module")
def web(server: Server) -> Iterator[Server]:
    """A container with the two public ports and one that somebody published by mistake."""
    # Every one leads to port 80 inside: a rule on the wrong side of the translation would show.
    ports = " ".join(f"-p {port}:80" for port in (*sorted(WEB), UNWANTED))
    server.sudo("docker rm -f web || true")
    server.sudo(f"docker run -d --name web --restart always {ports} {IMAGE} httpd -f -p 80")
    yield server
    server.sudo("docker rm -f web")


def scan(ports: str = "1-65535") -> frozenset[int]:
    return open_ports(vm.PUBLIC_ADDRESS, parse_ports(ports), timeout=1)


def test_only_80_and_443_are_open_from_outside(web: Server) -> None:
    assert web.machine.running_pid() is not None
    assert scan() == WEB


def test_a_published_docker_port_is_not_reachable(web: Server) -> None:
    # It does answer on the server itself, so the firewall is what stops it.
    on_the_server = web.ssh(f"curl -s -o /dev/null -w '%{{http_code}}' http://127.0.0.1:{UNWANTED}")

    assert on_the_server.stdout == "404"
    assert scan(str(UNWANTED)) == frozenset()


@pytest.fixture
def neighbour(server: Server) -> Iterator[tuple[str, int]]:
    """Something that listens in the admin network, as a computer in Tailscale would."""
    gateway = server.ssh("ip -4 route show default dev admin0").stdout.split()[2]
    # QEMU hands what is sent to the gateway to the loopback of this computer.
    with HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as listener:
        thread = threading.Thread(target=listener.serve_forever)
        thread.start()
        yield gateway, listener.server_port
        listener.shutdown()
        thread.join()


# A network of Compose has a card called br-<id>, the default one is docker0.
@pytest.mark.parametrize("network", ["bridge", "hub-check"])
def test_a_container_cannot_reach_the_admin_network(
    server: Server, neighbour: tuple[str, int], network: str
) -> None:
    address, port = neighbour
    # The server itself gets there: the address is right, and the firewall stops the container.
    assert server.ssh(f"timeout 5 bash -c '</dev/tcp/{address}/{port}'").returncode == 0
    if server.ssh(f"sudo -S -p '' docker network inspect {network}").returncode != 0:
        server.sudo(f"docker network create {network}")

    probe = f"nc -w 5 {address} {port} </dev/null && echo in || echo out"
    shown = server.sudo(f'docker run --rm --network {network} {IMAGE} sh -c "{probe}"')

    assert shown.strip() == "out"


def test_root_and_password_logins_are_refused(server: Server) -> None:
    root = server.ssh("true", user="root")
    offered = subprocess.run(
        [
            *("ssh", "-F", "none", "-p", str(vm.SSH_PORT)),
            *("-o", f"UserKnownHostsFile={server.machine.known_hosts}", "-o", "BatchMode=yes"),
            *("-o", "PubkeyAuthentication=no", f"{ADMIN}@127.0.0.1", "true"),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=SSH_SECONDS,
    )

    assert root.returncode == 255
    assert "Permission denied (publickey)" in root.stderr
    assert "Permission denied (publickey)" in offered.stderr


def test_second_run_changes_nothing(server: Server) -> None:
    recap = re.search(r"changed=(\d+)\s+unreachable=(\d+)\s+failed=(\d+)", server.play("site.yaml"))

    assert recap is not None
    assert recap.groups() == ("0", "0", "0")


def test_the_firewall_survives_a_restart_of_docker_and_of_the_machine(web: Server) -> None:
    web.sudo("systemctl restart docker")
    assert scan(f"22,80,443,{UNWANTED}") == WEB

    boot = web.ssh("cat /proc/sys/kernel/random/boot_id").stdout
    web.ssh("sudo -S -p '' systemctl reboot")
    deadline = time.monotonic() + RESTART_SECONDS
    while web.ssh("cat /proc/sys/kernel/random/boot_id").stdout in {"", boot}:
        assert time.monotonic() < deadline, "the machine did not come back"
        time.sleep(2)
    while scan("80") == frozenset():
        assert time.monotonic() < deadline, "the container did not come back"
        time.sleep(2)

    assert scan() == WEB
    assert web.ssh("swapon --show=NAME --noheadings").stdout.strip() == "/swapfile"
