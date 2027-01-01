"""`hub_watch` as root runs it, on a real Docker and the real table of `ops`."""

import json
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest
from testcontainers.core.container import DockerContainer

import hub_deploy
import hub_watch
from hub_deploy import STATE, State, StateStore
from hub_tools.testing.postgres import postgres_container, wait_until_provisioned
from hub_tools.testing.service_db import migrated_service_database
from hub_tools.testing.trapped_table import trapped_table

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
BUSYBOX: Final = (
    "busybox:1.37.0@sha256:5b0da975d434fb4475a57a353c505122dffbe8b066b7414a3a4391e20bc41028"
)
TIMEOUT_SECONDS: Final = 120


def run(*args: str) -> str:
    done = subprocess.run(
        args, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
    )
    assert done.returncode == 0, f"{args[:4]}: {done.stderr}"
    return done.stdout.strip()


@dataclass(frozen=True, slots=True, kw_only=True)
class Hub:
    project: str
    config: Path
    postgres: DockerContainer

    def start(self, service: str, *command: str, options: tuple[str, ...] = ()) -> str:
        labels = {"project": self.project, "service": service, "oneoff": "False"}
        marks = [
            part
            for name, value in labels.items()
            for part in ("--label", f"com.docker.compose.{name}={value}")
        ]
        return run("docker", "run", "--detach", *marks, *options, BUSYBOX, *command)

    def sql(self, query: str) -> str:
        psql = ["psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", "hub"]
        return run("docker", "exec", f"{self.project}-postgres-1", *psql, "-c", query)

    def checked(self, ago: str) -> None:
        self.sql(
            "INSERT INTO ops.component_status"
            " (component, healthy, misses, detail, checked_at, changed_at)"
            f" VALUES ('core', true, 0, 'ok', now() - interval '{ago}', now())"
            " ON CONFLICT (component) DO UPDATE SET checked_at = excluded.checked_at"
        )

    def server(self) -> hub_watch.Server:
        return hub_watch.Server.from_config(hub_deploy.load_config(self.config))


@pytest.fixture(scope="module")
def hub(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Hub]:
    folder = tmp_path_factory.mktemp("watch")
    project = f"hub-t7-{uuid.uuid4().hex[:8]}"
    backup, deploy = folder / "backup.toml", folder / "deploy.toml"
    missing = f'bot_token_file = "{folder}/token"\nchat_id_file = "{folder}/chat"\n'
    backup.write_text(f'project = "{project}"\nwork_dir = "{folder}/work"\n{missing}', "utf-8")
    deploy.write_text(f'state_dir = "{folder}/state"\nbackup_config = "{backup}"\n', "utf-8")
    (folder / "state").mkdir()
    installed = State(current="a" * 40, installed={"a" * 40: "sha256:" + "a" * 64})
    StateStore(folder / "state" / STATE).save(installed)
    container = postgres_container().with_name(f"{project}-postgres-1")
    try:
        container.start()
        wait_until_provisioned(container)
        yield Hub(project=project, config=deploy, postgres=container)
    finally:
        container.stop()


@pytest.fixture(autouse=True)
def _clean(hub: Hub) -> Iterator[None]:
    yield
    label = f"label=com.docker.compose.project={hub.project}"
    if found := run("docker", "ps", "--all", "--quiet", "--filter", label).split():
        run("docker", "rm", "--force", *found)


def test_the_silence_of_ops_is_read_from_its_table(hub: Hub) -> None:
    server = hub.server()
    assert server.ops_is_silent() is False  # the release that runs has no such table

    migrated_service_database("ops", hub.postgres, ROOT / "services" / "ops" / "migrations")

    assert server.ops_is_silent() is True  # nothing was ever checked
    hub.checked("9 minutes")
    assert server.ops_is_silent() is False
    hub.checked("11 minutes")
    assert server.ops_is_silent() is True


def test_a_replaced_table_gets_no_more_power_than_its_owner_has(hub: Hub) -> None:
    migrated_service_database("ops", hub.postgres, ROOT / "services" / "ops" / "migrations")
    hub.checked("1 minute")

    with trapped_table(hub.sql, "ops.component_status") as readers:
        assert hub.server().ops_is_silent() is False

        assert readers() == {"ops_svc"}


def test_every_container_of_the_project_has_a_status(hub: Hub) -> None:
    sick = ("--health-cmd", "false", "--health-interval", "1s", "--health-retries", "1")
    hub.start("gateway", "sleep", "1000")
    hub.start("core", "sleep", "1000", options=sick)
    hub.start("temporal", "true")
    job = ("--label", "com.docker.compose.oneoff=True")  # the last one of two equal labels counts
    hub.start("core-migrate", "true", options=job)
    docker = hub.server().docker
    deadline = time.monotonic() + TIMEOUT_SECONDS
    expected = {"gateway": "running -", "core": "running unhealthy", "temporal": "exited -"}

    while (found := docker.statuses(timeout=20)) != expected and time.monotonic() < deadline:
        time.sleep(0.5)

    assert found == expected


def test_the_script_counts_from_run_to_run_and_keeps_an_unsent_message(hub: Hub) -> None:
    """Started as the timer starts it. There is no bot here, so the third run cannot tell."""
    for service in ("core", "gateway", "postgres"):
        hub.start(service, "sleep", "1000")
    command = [sys.executable, hub_watch.__file__, "--config", str(hub.config)]

    runs = [
        subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
        for _ in range(3)
    ]

    assert [done.returncode for done in runs] == [0, 0, 1], runs[-1].stderr
    assert "temporal: there is no container" in runs[0].stderr
    assert "could not send a message" in runs[2].stderr
    kept = json.loads((hub.config.parent / "state" / "watch.json").read_text(encoding="utf-8"))
    assert kept == {"misses": {"temporal": 3}, "told": []}
