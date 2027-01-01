"""From a container to a restarted worker, through systemd, Ansible and sudo as on the real server.

The dev machine has neither the units nor the users, so this is the only proof before the server.
"""

import json
import shlex
import subprocess
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final

import pytest

from hub_tools.testing.postgres import compose_image
from hub_tools.testing.server import Server

pytestmark = pytest.mark.vm

PROJECT: Final = "personal-hub-staging"
POSTGRES: Final = f"{PROJECT}-postgres-1"
WORKER: Final = "learning-worker"
CONTAINER: Final = f"{PROJECT}-{WORKER}-1"
BUSYBOX: Final = "busybox:1.37.0"
PYTHON: Final = (
    "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)
STATE: Final = "/var/lib/hub/state.json"
ASK: Final = """\
import socket, sys
door = socket.socket(socket.AF_UNIX)
door.connect("/run/hub-runner/runner.sock")
door.sendall(sys.argv[1].encode() + b"\\n")
print(door.makefile().readline(), end="")
"""
TABLE: Final = """\
CREATE ROLE core_svc LOGIN;
CREATE SCHEMA core AUTHORIZATION core_svc;
SET ROLE core_svc;
CREATE TABLE core.approvals (id uuid PRIMARY KEY, kind text, details jsonb, status text,
  decided_at timestamptz, decided_via text)
"""
RESTART: Final = "/usr/bin/python3 /usr/local/lib/hub/hub_restart.py --config /etc/hub/deploy.toml"


@dataclass(frozen=True, slots=True, kw_only=True)
class Hub:
    """What a release would have put on the server, as far as a restart looks at it."""

    server: Server

    def sql(self, query: str) -> None:
        psql = f"psql -Xq -v ON_ERROR_STOP=1 -U postgres -d hub -c {shlex.quote(query)}"
        self.server.sudo(f"docker exec {POSTGRES} {psql}")

    def approve(self) -> str:
        approval_id = str(uuid.uuid4())
        self.sql(
            f"INSERT INTO core.approvals VALUES ('{approval_id}', 'ops.restart-service',"
            f""" '{{"service": "{WORKER}"}}', 'approved', now(), 'hub')"""
        )
        return approval_id

    def ask(self, approval_id: str, **changes: str) -> dict[str, Any]:
        """As `ops-worker` does: from a container with nothing but the folder of the socket."""
        request = {"version": 1, "playbook": "restart_service", "service": WORKER}
        message = json.dumps(request | {"approval_id": approval_id} | changes)
        limits = "--user 10001 --read-only --cap-drop ALL --security-opt no-new-privileges:true"
        mount = "--network none -v /run/hub-runner:/run/hub-runner:ro"
        code = f"python -c {shlex.quote(ASK)} {shlex.quote(message)}"
        shown = self.server.sudo(f"docker run --rm {limits} {mount} {PYTHON} {code}")
        answer: dict[str, Any] = json.loads(shown)
        return answer

    def stop_worker(self) -> None:
        self.server.sudo(f"docker stop -t 1 {CONTAINER}")

    def worker_runs(self) -> bool:
        shown = self.server.sudo(f"docker inspect --format '{{{{.State.Running}}}}' {CONTAINER}")
        return shown.strip() == "true"


@pytest.fixture(scope="module")
def hub(server: Server) -> Iterator[Hub]:
    found = Hub(server=server)
    commit = "a" * 40
    state = json.dumps({"current": commit, "installed": {commit: "sha256:" + "a" * 64}})
    labels = " ".join(
        f"--label com.docker.compose.{name}={value}"
        for name, value in {"project": PROJECT, "service": WORKER, "oneoff": "False"}.items()
    )
    remove = f"docker rm --force --volumes {POSTGRES} {CONTAINER}"
    server.sudo(f"{remove} || true")
    try:
        server.sudo(f"sh -c {shlex.quote(f'umask 077; echo {shlex.quote(state)} > {STATE}')}")
        settings = "--env POSTGRES_PASSWORD=throwaway --env POSTGRES_DB=hub"
        always = "--detach --restart unless-stopped"
        server.sudo(f"docker run {always} --name {POSTGRES} {settings} {compose_image()}")
        server.sudo(f"docker run {always} --name {CONTAINER} {labels} {BUSYBOX} sleep 1000000")
        ready = f"docker exec {POSTGRES} pg_isready -h 127.0.0.1 -U postgres"
        wait = f"for n in $(seq 60); do {ready} && exit 0; sleep 1; done; exit 1"
        server.sudo(f"sh -c {shlex.quote(wait)}")
        found.sql(TABLE)
        yield found
    finally:
        server.sudo(remove)
        server.sudo(f"rm -rf {STATE} /var/lib/hub/restarts")


def test_an_approved_restart_goes_through_every_step(hub: Hub) -> None:
    hub.stop_worker()
    approval_id = hub.approve()

    assert hub.ask(approval_id) == {"version": 1, "status": "restarted", "reason": ""}

    assert hub.worker_runs()
    kept = json.loads(hub.server.sudo(f"cat /var/lib/hub/restarts/{approval_id}.json"))
    assert (kept["service"], kept["status"], kept["before"]) == (WORKER, "restarted", "exited")
    journal = hub.server.sudo("journalctl -t hub-restart --no-pager -o cat")
    assert f"approval='{approval_id}' status=restarted" in journal
    assert hub.ask(approval_id)["reason"] == "approval-used"


def test_an_unapproved_restart_changes_nothing(hub: Hub) -> None:
    hub.stop_worker()

    answer = hub.ask(str(uuid.uuid4()))

    assert answer == {"version": 1, "status": "refused", "reason": "not-approved"}
    assert not hub.worker_runs()


def test_maintenance_is_seen_and_does_not_use_up_the_approval(hub: Hub) -> None:
    mark = "/var/lib/hub/backup-work/maintenance"
    approval_id = hub.approve()
    hub.server.sudo(f"sh -c 'mkdir -p -m 700 $(dirname {mark}) && touch {mark}'")
    try:
        assert hub.ask(approval_id)["reason"] == "maintenance"
    finally:
        hub.server.sudo(f"rm {mark}")

    assert hub.ask(approval_id)["status"] == "restarted"


def test_the_lock_of_a_deploy_is_seen_and_does_not_use_up_the_approval(hub: Hub) -> None:
    approval_id = hub.approve()
    hold = "flock /var/lib/hub/deploy.lock sleep 1000"
    hub.server.sudo(f"systemd-run --quiet --unit hold-the-lock {hold}")
    try:
        answer = hub.ask(approval_id)
    finally:
        hub.server.sudo("systemctl stop hold-the-lock")

    assert answer == {"version": 1, "status": "busy", "reason": "deploy-running"}
    assert hub.ask(approval_id)["status"] == "restarted"


def test_a_playbook_outside_the_whitelist_is_refused(hub: Hub) -> None:
    assert hub.ask(hub.approve(), playbook="site")["reason"] == "playbook-not-allowed"


@pytest.mark.parametrize("user", ["ops", "hub-runner", "nobody"])
def test_other_users_cannot_open_the_socket(server: Server, user: str) -> None:
    become = f"setpriv --reuid {user} --regid nogroup --clear-groups"

    refused = server.ssh(f"sudo -S -p '' {become} python3 -c {shlex.quote(ASK)} x")

    assert refused.returncode != 0
    assert "PermissionError" in refused.stderr


def test_the_runner_user_can_do_nothing_else_with_sudo(server: Server) -> None:
    def as_runner(command: str) -> subprocess.CompletedProcess[str]:
        return server.ssh(f"sudo -S -p '' -u hub-runner sudo -n {command}")

    allowed = f"{RESTART} --service {WORKER} --approval {uuid.uuid4()}"

    # `hub_restart.py` ran as root and refused by itself, so the rule works at all.
    assert as_runner(allowed).returncode == 3
    for other in (
        *("id", "docker ps", "/usr/bin/python3 -c 1", f"{allowed} --help"),
        allowed.replace("/etc/hub/deploy.toml", "/tmp/deploy.toml"),
        allowed.replace(WORKER, "core"),
        allowed.replace("hub_restart", "hub_deploy"),
    ):
        refused = as_runner(other)
        # The words of sudo itself: the script also ends with 1 when it cannot read its settings.
        assert "a password is required" in refused.stderr, other
        assert refused.stdout == "", other
    listed = server.sudo("id hub-runner")
    assert "docker" not in listed
    assert "sudo" not in listed


def test_sudo_drops_the_environment_of_the_runner_user(hub: Hub) -> None:
    """Each of them would give root another Docker, or code of somebody else."""
    folder = "/tmp/planted"
    planted = f"mkdir -p {folder} && echo 'raise SystemExit(99)' > {folder}/json.py"
    hub.server.sudo(f"-u hub-runner sh -c {shlex.quote(planted)}")
    evil = f"DOCKER_HOST=tcp://127.0.0.1:9 PYTHONPATH={folder} PATH={folder}:/usr/bin:/bin"
    command = f"{RESTART} --service {WORKER} --approval"
    try:
        # It did its work, so it used the real Docker and its own modules.
        hub.server.sudo(f"-u hub-runner env {evil} sudo -n {command} {hub.approve()}")
        for option in ("-E", f"PYTHONPATH={folder}"):
            kept = hub.server.ssh(
                f"sudo -S -p '' -u hub-runner env {evil} sudo -n {option} {command} {hub.approve()}"
            )
            assert kept.returncode == 1, option
            assert "not allowed to" in kept.stderr, option
    finally:
        hub.server.sudo(f"rm -rf {folder}")


def test_the_runner_user_cannot_change_what_it_runs(server: Server) -> None:
    paths = "/usr/local/lib/hub /opt/hub-runner /run/hub-runner"
    find = f"cd / && find {paths} -writable ! -type l ! -type s"

    writable = server.sudo(f"-u hub-runner sh -c {shlex.quote(find)}")

    assert writable == ""


def test_a_container_reaches_the_socket_through_the_mounted_folder(hub: Hub) -> None:
    """Also after the socket was made again: the container has the folder, not the old file."""
    code = f"python -c {shlex.quote(ASK)} x"
    mount = "-v /run/hub-runner:/run/hub-runner:ro"
    hub.server.sudo(f"docker run -d --name asker --user 10001 {mount} {PYTHON} sleep 1000")
    try:
        hub.server.sudo("systemctl restart hub-runner.socket")

        answer = json.loads(hub.server.sudo(f"docker exec asker {code}"))
    finally:
        hub.server.sudo("docker rm --force asker")

    assert answer["reason"] == "bad-request"


def test_an_emergency_stop_survives_the_playbook(server: Server) -> None:
    def door() -> tuple[str, str]:
        unit = "hub-runner.socket"
        active, enabled = (
            server.ssh(f"systemctl {ask} {unit}") for ask in ("is-active", "is-enabled")
        )
        return active.stdout.strip(), enabled.stdout.strip()

    try:
        # As somebody types it in a hurry: this is the text "false".
        server.play("site.yaml", "-e", "runner_enabled=false")

        assert door() == ("inactive", "disabled")
    finally:
        server.play("site.yaml")
    assert door() == ("active", "enabled")


def test_the_socket_is_back_after_a_reboot(hub: Hub) -> None:
    hub.server.reboot()

    assert hub.server.sudo("systemctl is-active hub-runner.socket").strip() == "active"
    assert hub.ask("x")["reason"] == "bad-approval-id"
