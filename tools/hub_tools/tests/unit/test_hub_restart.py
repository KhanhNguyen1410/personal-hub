"""When a service may be restarted: `hub_restart` with a fake server."""

import contextlib
import json
import signal
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Final

import pytest

import hub_restart
from hub_deploy import Attempt, Config, DeployError, DockerHost, LockedError, State, exclusive
from hub_restart import (
    APPROVAL_KIND,
    SERVICES,
    STEADY_SECONDS,
    HubHost,
    Result,
    Status,
    main,
    restart,
)
from ops.adapters.temporal import workflows

APPROVAL: Final = "0b9f6c1e-6d6b-4c1e-9d54-3f1f0a7f2c11"
WORKER: Final = "learning-worker"
SECRET: Final = "output of a command"
RUNS: Final = State(current="a" * 40, installed={"a" * 40: "sha256:" + "a" * 64})


class FakeHost:
    """A server with one container for each worker. `broken` holds the steps that fail."""

    def __init__(self) -> None:
        self.broken: set[str] = set()
        self.locked = False
        self.maintenance = False
        self.saved = RUNS
        self.approvals = {(WORKER, APPROVAL)}
        self.found = {service: [f"{service}-id"] for service in SERVICES}
        self.statuses = ["exited 0", "running 0", "running 0"]
        self.used: dict[str, Result | None] = {}
        self.restarted: list[str] = []
        self.waited: list[float] = []
        self.lines: list[str] = []

    def _step(self, name: str) -> None:
        if name in self.broken:
            raise DeployError(SECRET)

    @contextlib.contextmanager
    def exclusive(self) -> Iterator[None]:
        self._step("lock")
        if self.locked:
            message = "another deploy is running"
            raise LockedError(message)
        self.locked = True
        try:
            yield
        finally:
            self.locked = False

    def in_maintenance(self) -> bool:
        self._step("maintenance")
        return self.maintenance

    def state(self) -> State:
        self._step("state")
        return self.saved

    def approved(self, service: str, approval_id: str) -> bool:
        self._step("approval")
        return (service, approval_id) in self.approvals

    def containers(self, service: str) -> list[str]:
        self._step("containers")
        return self.found[service]

    def status(self, container: str) -> str:
        assert container == "learning-worker-id"
        self._step(f"status {len(self.statuses)}")
        return self.statuses.pop(0)

    def claim(self, service: str, approval_id: str) -> bool:
        assert service == WORKER
        self._step("claim")
        if approval_id in self.used:
            return False
        self.used[approval_id] = None
        return True

    def restart(self, container: str) -> None:
        assert self.locked
        assert self.used == {APPROVAL: None}  # marked as used before anything is touched
        self.restarted.append(container)
        self._step("restart")

    def wait(self, seconds: float) -> None:
        self.waited.append(seconds)

    def record(self, service: str, approval_id: str, result: Result) -> None:
        assert service == WORKER
        self._step("record")
        self.used[approval_id] = result

    def log(self, text: str) -> None:
        self.lines.append(text)


@pytest.fixture
def host() -> FakeHost:
    return FakeHost()


def ask(host: FakeHost, service: str = WORKER, approval_id: str = APPROVAL) -> Result:
    return restart(host, service=service, approval_id=approval_id)


def refused(reason: str) -> Result:
    return Result(status=Status.REFUSED, reason=reason)


# --- the way it should go --------------------------------------------------------------------


def test_an_approved_request_restarts_the_container(host: FakeHost) -> None:
    result = ask(host)

    assert result == Result(status=Status.RESTARTED, reason="", before="exited")
    assert host.restarted == ["learning-worker-id"]
    assert host.waited == [STEADY_SECONDS]


def test_the_result_is_kept_and_logged(host: FakeHost) -> None:
    result = ask(host)

    assert host.used == {APPROVAL: result}
    assert len(host.lines) == 1
    assert all(word in host.lines[0] for word in (WORKER, APPROVAL, "restarted", "exited"))


def test_paused_updates_do_not_stop_a_restart(host: FakeHost) -> None:
    host.saved = replace(RUNS, paused=True)

    assert ask(host).status is Status.RESTARTED


# --- what is refused -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "service", ["core", "postgres", "ops-worker", "", "learning-worker\n", "learning-worker; id"]
)
def test_a_service_outside_the_list_is_refused(host: FakeHost, service: str) -> None:
    assert ask(host, service=service) == refused("service-not-allowed")
    assert host.restarted == []


@pytest.mark.parametrize(
    "approval_id",
    ["", APPROVAL.upper(), APPROVAL.replace("-", ""), f"{APPROVAL}\n", "../state", "' OR true --"],
)
def test_an_id_that_is_not_a_plain_uuid_is_refused(host: FakeHost, approval_id: str) -> None:
    host.approvals.add((WORKER, approval_id))

    assert ask(host, approval_id=approval_id) == refused("bad-approval-id")
    assert host.restarted == []


def test_nothing_is_restarted_without_an_approval(host: FakeHost) -> None:
    host.approvals.clear()

    assert ask(host) == refused("not-approved")
    assert host.restarted == []
    assert host.used == {}


def test_an_approval_for_another_service_is_refused(host: FakeHost) -> None:
    host.approvals = {("trading-worker", APPROVAL)}

    assert ask(host) == refused("not-approved")
    assert host.restarted == []


def test_an_approval_works_once(host: FakeHost) -> None:
    first = ask(host)
    host.statuses = ["exited 0", "running 0", "running 0"]

    assert ask(host) == refused("approval-used")
    assert len(host.restarted) == 1
    assert host.used == {APPROVAL: first}  # the second answer does not replace the first


def test_maintenance_refuses(host: FakeHost) -> None:
    host.maintenance = True

    assert ask(host) == refused("maintenance")
    assert host.restarted == []


def test_a_server_without_a_release_refuses(host: FakeHost) -> None:
    host.saved = State()

    assert ask(host) == refused("nothing-installed")


@pytest.mark.parametrize("found", [[], ["one", "two"]])
def test_anything_but_one_container_is_refused(host: FakeHost, found: list[str]) -> None:
    host.found[WORKER] = found

    assert ask(host) == refused("no-container")
    assert host.used == {}


# --- busy ------------------------------------------------------------------------------------


def test_a_running_deploy_makes_it_busy(host: FakeHost) -> None:
    host.locked = True

    assert ask(host) == Result(status=Status.BUSY, reason="deploy-running")
    assert host.restarted == []


@pytest.mark.parametrize("current", [RUNS, State()])
def test_an_interrupted_deploy_makes_it_busy(host: FakeHost, current: State) -> None:
    host.saved = replace(current, attempt=Attempt(commit="b" * 40, digest="d", kind="deploy"))

    assert ask(host) == Result(status=Status.BUSY, reason="deploy-unfinished")
    assert host.restarted == []


def test_busy_and_maintenance_do_not_use_up_the_approval(host: FakeHost) -> None:
    host.locked = True
    ask(host)
    host.locked, host.maintenance = False, True
    ask(host)
    host.maintenance = False

    assert ask(host).status is Status.RESTARTED


# --- failures --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        ("lock", "lock-unavailable"),
        ("maintenance", "maintenance-unknown"),
        ("state", "state-unreadable"),
        ("approval", "approval-unknown"),
        ("containers", "docker-unavailable"),
        ("status 3", "docker-unavailable"),
        ("claim", "approval-not-marked"),
    ],
)
def test_what_cannot_be_told_restarts_nothing(host: FakeHost, step: str, reason: str) -> None:
    """Above all an unreadable maintenance mark, which must never pass for "no maintenance"."""
    host.broken = {step}

    assert ask(host) == Result(status=Status.FAILED, reason=reason)
    assert host.restarted == []
    assert host.used == {}


def test_a_restart_that_docker_refuses_failed_and_used_the_approval(host: FakeHost) -> None:
    host.broken = {"restart"}

    result = ask(host)

    assert result == Result(status=Status.FAILED, reason="restart-failed", before="exited")
    assert host.used == {APPROVAL: result}


@pytest.mark.parametrize(
    ("first", "second"),
    [("running 0", "exited 0"), ("running 0", "running 3"), ("restarting 1", "restarting 1")],
)
def test_a_container_that_does_not_stay_up_failed(host: FakeHost, first: str, second: str) -> None:
    host.statuses = ["exited 0", first, second]

    result = ask(host)

    assert result == Result(status=Status.FAILED, reason="not-running", before="exited")
    assert host.used == {APPROVAL: result}


def test_a_result_that_cannot_be_kept_is_still_told(host: FakeHost) -> None:
    host.broken = {"record"}

    assert ask(host).status is Status.RESTARTED
    assert any(SECRET in line for line in host.lines)


# --- the command -----------------------------------------------------------------------------


def command(service: str = WORKER) -> list[str]:
    return ["--config", "/etc/hub/deploy.toml", "--service", service, "--approval", APPROVAL]


@pytest.fixture
def server(host: FakeHost, monkeypatch: pytest.MonkeyPatch) -> FakeHost:
    monkeypatch.setattr(hub_restart.HubHost, "from_config", lambda _path: host)
    return host


def test_the_output_is_one_json_line_without_command_output(
    server: FakeHost, capfd: pytest.CaptureFixture[str]
) -> None:
    server.broken = {"restart"}

    code = main(command())

    shown = capfd.readouterr()
    assert code == 1
    assert shown.out.count("\n") == 1
    assert json.loads(shown.out) == {
        "status": "failed",
        "reason": "restart-failed",
        "before": "exited",
    }
    assert SECRET not in shown.out + shown.err


def test_the_exit_code_tells_the_result(server: FakeHost) -> None:
    assert main(command()) == 0
    assert main(command("core")) == 3
    server.locked = True
    assert main(command()) == 4


def test_a_server_without_settings_answers_as_well(
    tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    code = main(["--config", str(tmp_path / "none.toml"), *command()[2:]])

    assert code == 1
    assert json.loads(capfd.readouterr().out)["reason"] == "bad-config"


def test_a_script_that_is_stopped_says_so_in_the_journal(
    server: FakeHost, monkeypatch: pytest.MonkeyPatch
) -> None:
    lines: list[str] = []
    monkeypatch.setattr(hub_restart, "_log", lines.append)
    before = signal.getsignal(signal.SIGTERM)
    monkeypatch.setattr(server, "wait", lambda _seconds: signal.raise_signal(signal.SIGTERM))
    try:
        with pytest.raises(SystemExit):
            main(command())
    finally:
        signal.signal(signal.SIGTERM, before)

    assert any("stopped" in line and APPROVAL in line for line in lines)
    assert server.used == {APPROVAL: None}


def test_the_kind_is_the_one_the_workflow_asks_for() -> None:
    assert workflows.APPROVAL_KIND == APPROVAL_KIND


# --- the files on the server -----------------------------------------------------------------


@pytest.fixture
def real(tmp_path: Path) -> HubHost:
    """Only its files are used here; Docker and Postgres are in the integration test."""
    (tmp_path / "backup.toml").write_text(f'work_dir = "{tmp_path}/work"\n', encoding="utf-8")
    config = Config(state_dir=str(tmp_path), backup_config=str(tmp_path / "backup.toml"))
    return HubHost(server=DockerHost.from_config(config))


def test_an_approval_is_marked_on_the_disk_once(real: HubHost, tmp_path: Path) -> None:
    assert real.claim(WORKER, APPROVAL) is True
    assert real.claim(WORKER, APPROVAL) is False

    mark = tmp_path / "restarts" / f"{APPROVAL}.json"
    assert mark.stat().st_mode & 0o777 == 0o600
    assert mark.parent.stat().st_mode & 0o777 == 0o700
    assert json.loads(mark.read_text(encoding="utf-8"))["service"] == WORKER


def test_the_mark_becomes_the_record_and_stays_a_mark(real: HubHost, tmp_path: Path) -> None:
    real.claim(WORKER, APPROVAL)
    real.record(WORKER, APPROVAL, Result(status=Status.RESTARTED, reason="", before="exited"))

    [mark] = (tmp_path / "restarts").iterdir()
    kept = json.loads(mark.read_text(encoding="utf-8"))
    assert (kept["service"], kept["status"], kept["before"]) == (WORKER, "restarted", "exited")
    assert kept["at"].endswith("Z")
    assert real.claim(WORKER, APPROVAL) is False


def test_a_folder_that_cannot_be_used_is_not_an_unused_approval(
    real: HubHost, tmp_path: Path
) -> None:
    (tmp_path / "restarts").write_text("a file, not a folder", encoding="utf-8")

    with pytest.raises(DeployError, match="restarts"):
        real.claim(WORKER, APPROVAL)


def test_the_lock_is_the_one_of_a_deploy(
    real: HubHost, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hub_restart, "LOCK_WAIT_SECONDS", 0)

    with (
        exclusive(tmp_path, wait=0),
        pytest.raises(LockedError),
        real.exclusive(),
    ):
        pytest.fail("a restart in the middle of a deploy")
