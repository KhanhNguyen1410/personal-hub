"""`hub_restart` as root runs it, on a real Docker and a real `core.approvals`."""

import json
import subprocess
import sys
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import pytest

import hub_restart
from hub_deploy import STATE, State, StateStore
from hub_tools.testing.postgres import postgres_container, wait_until_provisioned
from hub_tools.testing.service_db import migrated_service_database
from hub_tools.testing.trapped_table import trapped_table

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
BUSYBOX: Final = (
    "busybox:1.37.0@sha256:5b0da975d434fb4475a57a353c505122dffbe8b066b7414a3a4391e20bc41028"
)
WORKER: Final = "learning-worker"
# Every start leaves a line in the container's own files, which only the same container still has.
SCRIPT: Final = "echo start >> /starts; trap 'exit 0' TERM; while true; do sleep 1; done"
TIMEOUT_SECONDS: Final = 120


def run(*args: str) -> str:
    done = subprocess.run(
        args, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
    )
    assert done.returncode == 0, f"{args[:4]}: {done.stderr}"
    return done.stdout.strip()


@dataclass(frozen=True, slots=True, kw_only=True)
class Server:
    directory: Path
    project: str

    @property
    def worker(self) -> str:
        return f"{self.project}-{WORKER}-1"

    def start_worker(self, script: str = SCRIPT) -> None:
        labels = {"project": self.project, "service": WORKER, "oneoff": "False"}
        options = [
            part
            for name, value in labels.items()
            for part in ("--label", f"com.docker.compose.{name}={value}")
        ]
        options += ["--name", self.worker, "--restart", "unless-stopped"]
        run("docker", "run", "--detach", *options, BUSYBOX, "sh", "-c", script)

    def approval(self, **changes: str) -> str:
        """A row as `core` writes it. The values of `changes` are SQL."""
        approval_id = str(uuid.uuid4())
        row = {
            "id": f"'{approval_id}'",
            "kind": "'ops.restart-service'",
            "title": "'Restart?'",
            "details": f"""'{{"service": "{WORKER}"}}'""",
            "status": "'approved'",
            "workflow_id": f"'ops.recover.{WORKER}'",
            "idempotency_key": f"'{approval_id}'",
            "created_at": "now()",
            "expires_at": "now() + interval '1 hour'",
            "decided_at": "now()",
            "decided_via": "'hub'",
        } | changes
        names, values = ", ".join(row), ", ".join(row.values())
        self.sql(f"INSERT INTO core.approvals ({names}) VALUES ({values})")
        return approval_id

    def sql(self, query: str) -> str:
        psql = ["psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "hub"]
        return run("docker", "exec", f"{self.project}-postgres-1", *psql, "-c", query)

    def command(self, approval_id: str) -> list[str]:
        config = str(self.directory / "deploy.toml")
        script = [sys.executable, hub_restart.__file__, "--config", config]
        return [*script, "--service", WORKER, "--approval", approval_id]

    def restart(self, approval_id: str) -> dict[str, Any]:
        done = subprocess.run(
            self.command(approval_id),
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
        assert done.stderr == ""
        answer: dict[str, Any] = json.loads(done.stdout)
        return answer | {"code": done.returncode}

    def container(self) -> str:
        return run("docker", "inspect", "--format", "{{.Id}} {{.Image}}", self.worker)

    def is_running(self) -> bool:
        return run("docker", "inspect", "--format", "{{.State.Running}}", self.worker) == "true"

    def starts(self) -> int:
        return run("docker", "exec", self.worker, "cat", "/starts").count("start")


@pytest.fixture(scope="module")
def project() -> Iterator[str]:
    """One Postgres for the whole file; every test makes its own approval and its own worker."""
    name = f"hub-t4-{uuid.uuid4().hex[:8]}"
    container = postgres_container().with_name(f"{name}-postgres-1")
    try:
        container.start()
        wait_until_provisioned(container)
        migrated_service_database("core", container, ROOT / "services" / "core" / "migrations")
        yield name
    finally:
        container.stop()


@pytest.fixture
def server(tmp_path: Path, project: str) -> Iterator[Server]:
    (tmp_path / "backup.toml").write_text(
        f'project = "{project}"\nwork_dir = "{tmp_path}/work"\n', encoding="utf-8"
    )
    (tmp_path / "deploy.toml").write_text(
        f'state_dir = "{tmp_path}/state"\nbackup_config = "{tmp_path}/backup.toml"\n',
        encoding="utf-8",
    )
    (tmp_path / "state").mkdir()
    installed = State(current="a" * 40, installed={"a" * 40: "sha256:" + "a" * 64})
    StateStore(tmp_path / "state" / STATE).save(installed)
    found = Server(directory=tmp_path, project=project)
    try:
        yield found
    finally:
        subprocess.run(
            ["docker", "rm", "--force", found.worker],
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )


def test_a_stopped_container_runs_again_unchanged(server: Server) -> None:
    server.start_worker()
    before = server.container()
    run("docker", "stop", server.worker)
    approval_id = server.approval()

    answer = server.restart(approval_id)

    assert answer == {"status": "restarted", "reason": "", "before": "exited", "code": 0}
    assert server.is_running()
    assert server.container() == before
    assert server.starts() == 2
    kept = json.loads((server.directory / "state/restarts" / f"{approval_id}.json").read_text())
    assert (kept["service"], kept["status"]) == (WORKER, "restarted")


def test_a_container_that_dies_again_is_a_failure(server: Server) -> None:
    server.start_worker("exit 1")

    answer = server.restart(server.approval())

    assert (answer["status"], answer["reason"], answer["code"]) == ("failed", "not-running", 1)


def test_an_old_approval_is_refused(server: Server) -> None:
    server.start_worker()
    run("docker", "stop", server.worker)

    old = server.restart(server.approval(decided_at="now() - interval '901 seconds'"))
    early = server.restart(server.approval(decided_at="now() + interval '1 hour'"))

    assert (old["reason"], early["reason"]) == ("not-approved", "not-approved")
    assert not server.is_running()
    assert server.restart(server.approval(decided_at="now() - interval '800 seconds'"))["code"] == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "'pending'", "decided_at": "NULL", "decided_via": "NULL"},
        {"status": "'rejected'"},
        {"status": "'expired'", "decided_via": "NULL"},
    ],
    ids=["pending", "rejected", "expired"],
)
def test_a_pending_rejected_or_expired_approval_is_refused(
    server: Server, changes: dict[str, str]
) -> None:
    server.start_worker()
    run("docker", "stop", server.worker)

    answer = server.restart(server.approval(**changes))

    assert (answer["status"], answer["reason"], answer["code"]) == ("refused", "not-approved", 3)
    assert not server.is_running()


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "'learning.publish'"},
        {"details": """'{"service": "trading-worker"}'"""},
        {"details": "'{}'"},
        {"decided_via": "NULL"},
    ],
    ids=["kind", "service", "no-service", "nobody"],
)
def test_an_approval_of_something_else_is_refused(server: Server, changes: dict[str, str]) -> None:
    server.start_worker()
    run("docker", "stop", server.worker)

    assert server.restart(server.approval(**changes))["reason"] == "not-approved"
    assert server.restart(str(uuid.uuid4()))["reason"] == "not-approved"
    assert not server.is_running()


def test_a_replaced_table_gets_no_more_power_than_its_owner_has(server: Server) -> None:
    server.start_worker()
    approval_id = server.approval()

    with trapped_table(server.sql, "core.approvals") as readers:
        assert server.restart(approval_id)["status"] == "restarted"

        assert readers() == {"core_svc"}


def test_two_calls_at_once_restart_once(server: Server) -> None:
    server.start_worker()
    command = server.command(server.approval())

    calls = [subprocess.Popen(command, stdout=subprocess.PIPE, text=True) for _ in range(2)]
    answers = [json.loads(call.communicate(timeout=TIMEOUT_SECONDS)[0]) for call in calls]

    # The second one waits for the lock, and finds the approval used or gives up waiting.
    statuses = sorted(answer["status"] for answer in answers)
    assert statuses in (["refused", "restarted"], ["busy", "restarted"])
    assert server.starts() == 2
