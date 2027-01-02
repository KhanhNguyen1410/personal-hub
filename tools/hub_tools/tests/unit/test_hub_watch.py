"""What `hub-watch` tells the phone of the owner, and when it stays silent."""

import configparser
import contextlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest

import hub_backup
import hub_watch
from hub_deploy import STATE, Config, DeployError, DockerHost, State, StateStore, exclusive
from hub_watch import CHECKS_BEFORE_TELLING, Server, WatchState, WatchStore, decide, problems, watch

HOST: Final = Path(__file__).parents[4] / "deploy" / "host"
WORKER: Final = "learning-worker"
SECRET: Final = "output of a command"
RUNNING: Final = {
    "core": "running healthy",
    "gateway": "running -",
    "postgres": "running healthy",
    "temporal": "running healthy",
    "learning-worker": "running -",
    "ops-worker": "running -",
}


class FakeHost:
    def __init__(self) -> None:
        self.running = dict(RUNNING)
        self.docker_answers = True
        self.postgres_answers = True
        self.silent = False
        self.leave_alone = ""
        self.online = True
        self.sent: list[str] = []
        self.lines: list[str] = []

    def pause_reason(self) -> str:
        return self.leave_alone

    def statuses(self) -> dict[str, str]:
        if not self.docker_answers:
            raise DeployError(SECRET)
        return self.running

    def ops_is_silent(self) -> bool:
        if not self.postgres_answers:
            raise DeployError(SECRET)
        return self.silent

    def send(self, text: str) -> bool:
        if self.online:
            self.sent.append(text)
        return self.online

    def log(self, text: str) -> None:
        self.lines.append(text)


@pytest.fixture
def host() -> FakeHost:
    return FakeHost()


@pytest.fixture
def store(tmp_path: Path) -> WatchStore:
    return WatchStore(tmp_path / "watch.json")


def check(host: FakeHost, store: WatchStore, times: int = CHECKS_BEFORE_TELLING) -> None:
    for _ in range(times):
        watch(host, store)


# --- when it speaks --------------------------------------------------------------------------


def test_a_dead_container_is_told_after_three_checks(host: FakeHost, store: WatchStore) -> None:
    host.running["temporal"] = "exited -"

    check(host, store, 2)
    assert host.sent == []
    check(host, store, 1)

    assert host.sent == ["🔥 temporal: the container is exited"]


def test_it_is_told_once_and_again_when_it_is_over(host: FakeHost, store: WatchStore) -> None:
    host.running["temporal"] = "exited -"
    check(host, store, 10)
    host.running["temporal"] = "running healthy"
    check(host, store, 10)

    assert host.sent == ["🔥 temporal: the container is exited", "✅ temporal is fine again"]


def test_a_problem_that_goes_away_by_itself_is_not_told(host: FakeHost, store: WatchStore) -> None:
    for _ in range(4):
        host.running["core"] = "restarting -"
        check(host, store, 2)
        host.running["core"] = "running healthy"
        check(host, store, 1)

    assert host.sent == []


def test_everything_found_in_one_check_is_one_message(host: FakeHost, store: WatchStore) -> None:
    host.running |= {"core": "running unhealthy", "temporal": "exited -"}

    check(host, store)

    assert host.sent == [
        "🔥 core: the container is unhealthy\n🔥 temporal: the container is exited"
    ]


def test_a_worker_message_points_to_the_approval(host: FakeHost, store: WatchStore) -> None:
    host.running[WORKER] = "exited -"

    check(host, store)

    assert host.sent == [f"🔥 {WORKER}: the container is exited. Mở Hub, mục Duyệt."]


def test_a_service_every_release_has_is_missed(host: FakeHost) -> None:
    """A container that was removed is in no list of Docker."""
    del host.running["temporal"]

    assert problems(host) == {"temporal": "there is no container"}


# --- what cannot be seen ---------------------------------------------------------------------


def test_docker_that_does_not_answer_is_told(host: FakeHost, store: WatchStore) -> None:
    host.docker_answers = False

    check(host, store)

    assert host.sent == ["🔥 docker: does not answer"]
    assert SECRET in host.lines[0]  # only the journal gets the details


def test_docker_that_does_not_answer_is_not_the_end_of_another_problem(
    host: FakeHost, store: WatchStore
) -> None:
    host.running["temporal"] = "exited -"
    check(host, store)
    host.docker_answers = False
    check(host, store)
    host.docker_answers = True
    check(host, store)

    assert host.sent == [
        "🔥 temporal: the container is exited",
        "🔥 docker: does not answer",
        "✅ docker is fine again",
    ]


def test_a_silent_ops_worker_is_told(host: FakeHost, store: WatchStore) -> None:
    host.silent = True

    check(host, store)

    assert host.sent == ["🔥 ops-worker: no check for more than 10 minutes"]


def test_a_postgres_that_does_not_answer_is_told(host: FakeHost, store: WatchStore) -> None:
    """Its container may run all the same."""
    host.postgres_answers = False

    check(host, store)

    assert host.sent == ["🔥 postgres: does not answer"]


def test_a_silent_ops_worker_is_not_fine_because_postgres_is_away(
    host: FakeHost, store: WatchStore
) -> None:
    host.silent = True
    check(host, store)
    host.running["postgres"] = "exited -"
    host.postgres_answers = False
    check(host, store)

    assert host.sent[1:] == ["🔥 postgres: the container is exited"]


def test_a_release_without_ops_is_not_an_alarm(host: FakeHost) -> None:
    del host.running["ops-worker"]
    host.silent = True

    assert problems(host) == {}


# --- when it must not count ------------------------------------------------------------------


def test_a_deploy_or_a_restore_is_not_an_alarm(host: FakeHost, store: WatchStore) -> None:
    host.running["core"] = "exited -"
    check(host, store, 2)
    host.leave_alone = "a deploy is running"
    check(host, store, 10)
    assert host.sent == []
    assert store.load().misses == {"core": 2}

    host.leave_alone = ""
    check(host, store, 1)

    assert len(host.sent) == 1


# --- messages that do not arrive -------------------------------------------------------------


def test_a_message_that_was_not_sent_is_sent_later(host: FakeHost, store: WatchStore) -> None:
    host.running["core"] = "exited -"
    host.online = False
    check(host, store)
    assert watch(host, store) is False
    host.online = True
    assert watch(host, store) is True
    host.online = False
    host.running["core"] = "running healthy"
    check(host, store)
    host.online = True
    check(host, store)

    assert host.sent == ["🔥 core: the container is exited", "✅ core is fine again"]


def test_a_damaged_memory_starts_again_from_nothing(host: FakeHost, store: WatchStore) -> None:
    for text in ("{", "[]", '{"misses": {"core": "3"}, "told": []}', '{"misses": {}, "told": [1]}'):
        store.path.write_text(text, encoding="utf-8")
        assert store.load() == WatchState()

    host.running["core"] = "exited -"
    check(host, store)

    assert len(host.sent) == 1


def test_the_decision_does_not_change_what_it_was_given() -> None:
    before = WatchState(misses={"core": 2}, told=frozenset())

    after, messages = decide(before, {"core": "x"})

    assert before == WatchState(misses={"core": 2}, told=frozenset())
    assert after == WatchState(misses={"core": 3}, told=frozenset({"core"}))
    assert messages == ["🔥 core: x"]


# --- the real server, without Docker ---------------------------------------------------------


@pytest.fixture
def server(tmp_path: Path) -> Server:
    settings = tmp_path / "backup.toml"
    settings.write_text(
        f'project = "hub-test"\nwork_dir = "{tmp_path}/work"\n'
        f'bot_token_file = "{tmp_path}/token"\nchat_id_file = "{tmp_path}/chat"\n',
        encoding="utf-8",
    )
    config = Config(state_dir=str(tmp_path / "state"), backup_config=str(settings))
    (tmp_path / "state").mkdir()
    (tmp_path / "work").mkdir()
    return Server(docker=DockerHost.from_config(config))


def install(tmp_path: Path) -> None:
    commit = "a" * 40
    state = State(current=commit, installed={commit: "sha256:" + "a" * 64})
    StateStore(tmp_path / "state" / STATE).save(state)


def test_an_empty_server_is_left_alone(server: Server) -> None:
    assert server.pause_reason() == "nothing is installed"


def test_the_server_is_left_alone_during_maintenance(server: Server, tmp_path: Path) -> None:
    install(tmp_path)
    assert server.pause_reason() == ""

    hub_backup.begin_maintenance(tmp_path / "work")

    assert server.pause_reason() == "maintenance"


def test_the_lock_of_a_deploy_is_seen_and_not_kept(server: Server, tmp_path: Path) -> None:
    install(tmp_path)

    with exclusive(tmp_path / "state", wait=0):
        assert server.pause_reason() == "a deploy or a restart is running"

    assert server.pause_reason() == ""
    with exclusive(tmp_path / "state", wait=0):  # a deploy may begin while the check goes on
        pass


def test_a_message_goes_straight_to_the_alert_bot(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[str, Path, Path]] = []

    def send(text: str, *, token_file: Path, chat_id_file: Path) -> None:
        sent.append((text, token_file, chat_id_file))

    monkeypatch.setattr(hub_backup, "send_telegram", send)

    assert server.send("🔥 core: x") is True
    text = "🔥 core: x\nhub-test: journalctl -u hub-watch"
    assert sent == [(text, tmp_path / "token", tmp_path / "chat")]


def test_a_message_that_cannot_be_sent_is_not_a_crash(
    server: Server, capsys: pytest.CaptureFixture[str]
) -> None:
    assert server.send("🔥 core: x") is False  # there is no token file
    assert "could not send" in capsys.readouterr().err


@contextlib.contextmanager
def _main_with(host: FakeHost, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[str]:
    path = tmp_path / "deploy.toml"
    path.write_text(f'state_dir = "{tmp_path}"\n', encoding="utf-8")
    monkeypatch.setattr(hub_watch.Server, "from_config", lambda _config: host)
    yield str(path)


def test_the_command_remembers_between_two_runs(
    host: FakeHost, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host.running["core"] = "exited -"
    with _main_with(host, monkeypatch, tmp_path) as path:
        codes = [hub_watch.main(["--config", path]) for _ in range(3)]

    assert codes == [0, 0, 0]
    assert len(host.sent) == 1
    saved = json.loads((tmp_path / "watch.json").read_text(encoding="utf-8"))
    assert saved == {"misses": {"core": 3}, "told": ["core"]}


def test_the_command_fails_when_a_message_was_not_sent(
    host: FakeHost, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host.running["core"] = "exited -"
    host.online = False
    with _main_with(host, monkeypatch, tmp_path) as path:
        codes = [hub_watch.main(["--config", path]) for _ in range(3)]

    assert codes == [0, 0, 1]


def test_settings_that_cannot_be_read_are_a_failure(tmp_path: Path) -> None:
    assert hub_watch.main(["--config", str(tmp_path / "missing.toml")]) == 1


# --- the units -------------------------------------------------------------------------------


def unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read_string((HOST / name).read_text(encoding="utf-8"))
    return parser


def test_it_watches_every_two_minutes_but_not_right_after_a_boot() -> None:
    timer = unit("hub-watch.timer")["Timer"]

    assert (timer["OnBootSec"], timer["OnUnitInactiveSec"]) == ("5min", "2min")


def test_it_also_runs_when_docker_is_dead() -> None:
    watcher = unit("hub-watch.service")

    for option in ("Requires", "BindsTo", "Requisite", "PartOf"):
        assert option not in watcher["Unit"]
    service = watcher["Service"]
    assert service["Type"] == "oneshot"
    assert service["ExecStart"] == (
        "/usr/bin/python3 /usr/local/lib/hub/hub_watch.py --config /etc/hub/deploy.toml"
    )
    assert service["ReadWritePaths"] == "/var/lib/hub"
    assert "TimeoutStartSec" in service
