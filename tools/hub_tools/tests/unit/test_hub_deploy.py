"""When a release is installed, and what happens when it fails: `hub_deploy` with a fake server."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Final

import pytest

from hub_deploy import (
    RETRY_SECONDS,
    TELL_AFTER_SECONDS,
    DeployError,
    Outcome,
    Release,
    State,
    StateStore,
    deploy,
    exclusive,
    pause,
    resume,
    rollback,
    update,
)

NOW: Final = 1_800_000_000.0


def release(letter: str) -> Release:
    return Release(commit=letter * 40, digest=f"sha256:{letter * 64}", images={})


A, B, C = release("a"), release("b"), release("c")


class PowerLoss(BaseException):
    """The process is gone: nothing after this runs, not even an `except`."""


class FakeHost:
    """A server that remembers what was asked of it. `broken` holds the steps that fail."""

    def __init__(self, newest: Release = B) -> None:
        self.newest = newest
        self.broken: set[str] = set()
        self.power_loss_at = ""
        self.calls: list[str] = []
        self.messages: list[str] = []
        self.data = True
        self.in_memory: set[str] = set()
        self.kept: set[str] = set()

    def _step(self, name: str, target: Release | None = None) -> None:
        call = f"{name} {target.commit[0]}" if target else name
        self.calls.append(call)
        if self.power_loss_at in {name, call}:
            raise PowerLoss
        if self.broken & {name, call}:
            message = f"{name} broke"
            raise DeployError(message)

    def latest(self) -> Release:
        self._step("latest")
        return self.newest

    def load(self, commit: str, digest: str) -> Release:
        found = release(commit[0])
        assert found.digest == digest
        return found

    def pull(self, target: Release) -> None:
        self._step("pull", target)

    def decrypt(self, target: Release) -> None:
        self._step("decrypt", target)
        self.in_memory.add(target.commit)

    def prepared(self, commit: str, digest: str) -> bool:
        assert release(commit[0]).digest == digest
        return commit in self.in_memory

    def has_data(self) -> bool:
        self._step("has_data")
        return self.data

    def backup(self) -> None:
        self._step("backup")

    def migrate(self, target: Release) -> None:
        self._step("migrate", target)
        self.data = True

    def start(self, target: Release) -> None:
        self._step("start", target)

    def healthy(self, target: Release) -> bool:
        self.calls.append(f"healthy {target.commit[0]}")
        return not self.broken & {"healthy", f"healthy {target.commit[0]}"}

    def notify(self, text: str) -> None:
        self.messages.append(text)

    def clean(self, keep: Sequence[tuple[str, str]]) -> None:
        self.kept = {commit[0] for commit, _ in keep}

    def reboot(self) -> None:
        self.power_loss_at = ""
        self.in_memory.clear()
        self.calls.clear()


def running(host: FakeHost) -> str:
    """The release that was started last."""
    return next(call for call in reversed(host.calls) if call.startswith("start ")).split()[1]


@pytest.fixture
def host() -> FakeHost:
    found = FakeHost()
    found.in_memory.add(A.commit)
    return found


@pytest.fixture
def store(tmp_path: Path) -> StateStore:
    """Release A runs."""
    found = StateStore(tmp_path / "state.json")
    found.save(State(current=A.commit, installed={A.commit: A.digest}))
    return found


# --- a new release ---------------------------------------------------------------------------


def test_a_new_release_is_installed_in_the_order_of_the_adr(
    host: FakeHost, store: StateStore
) -> None:
    assert update(host, store, now=NOW) is Outcome.INSTALLED

    assert host.calls == [
        *("latest", "pull b", "decrypt b", "has_data", "backup"),
        *("migrate b", "start b", "healthy b"),
    ]
    state = store.load()
    assert (state.current, state.previous, state.attempt) == (B.commit, A.commit, None)
    assert host.kept == {"a", "b"}
    assert host.messages == []


def test_the_running_release_is_not_installed_again(host: FakeHost, store: StateStore) -> None:
    host.newest = A

    assert update(host, store, now=NOW) is Outcome.UP_TO_DATE

    assert host.calls == ["latest"]


def test_missing_image_leaves_the_running_release_alone(host: FakeHost, store: StateStore) -> None:
    before = store.load()
    host.broken = {"pull b"}

    assert update(host, store, now=NOW) is Outcome.POSTPONED

    assert host.calls == ["latest", "pull b"]
    assert replace(store.load(), trouble=None) == before


def test_an_image_that_arrives_later_is_installed_by_the_next_run(
    host: FakeHost, store: StateStore
) -> None:
    host.broken = {"pull b"}
    update(host, store, now=NOW)
    host.broken = set()

    assert update(host, store, now=NOW + 120) is Outcome.INSTALLED

    assert store.load().trouble is None


def test_a_registry_that_stays_away_is_reported_once(host: FakeHost, store: StateStore) -> None:
    host.broken = {"latest"}

    update(host, store, now=NOW)
    assert host.messages == []
    for minutes in range(2, 90, 2):
        update(host, store, now=NOW + minutes * 60)

    assert TELL_AFTER_SECONDS < 80 * 60
    assert len(host.messages) == 1


def test_failed_backup_stops_the_deploy_and_is_not_repeated_every_two_minutes(
    host: FakeHost, store: StateStore
) -> None:
    host.broken = {"backup"}

    assert update(host, store, now=NOW) is Outcome.POSTPONED
    assert update(host, store, now=NOW + 120) is Outcome.WAITING
    assert update(host, store, now=NOW + RETRY_SECONDS + 1) is Outcome.POSTPONED

    assert host.calls.count("backup") == 2
    assert not [call for call in host.calls if call.startswith(("migrate", "start"))]
    assert B.commit not in store.load().failed
    assert len(host.messages) == 1


def test_failed_migration_does_not_start_the_new_release(host: FakeHost, store: StateStore) -> None:
    host.broken = {"migrate b"}

    assert update(host, store, now=NOW) is Outcome.WENT_BACK

    assert "start b" not in host.calls
    # The migration step may have changed the passwords of the database roles already.
    assert running(host) == "a"
    assert store.load().failed == {B.commit}


@pytest.mark.parametrize("step", ["start b", "healthy b"])
def test_unhealthy_release_rolls_back_and_is_marked_failed(
    host: FakeHost, store: StateStore, step: str
) -> None:
    host.broken = {step}

    assert update(host, store, now=NOW) is Outcome.WENT_BACK

    assert host.calls[-3:] == ["decrypt a", "start a", "healthy a"]
    state = store.load()
    assert (state.current, state.attempt) == (A.commit, None)
    assert state.failed == {B.commit}
    [message] = host.messages
    assert B.commit[:7] in message
    assert A.commit[:7] in message


def test_failed_release_is_not_tried_again(host: FakeHost, store: StateStore) -> None:
    host.broken = {"healthy b"}
    update(host, store, now=NOW)
    host.calls.clear()

    assert update(host, store, now=NOW + 120) is Outcome.SKIPPED

    assert host.calls == ["latest"]
    assert len(host.messages) == 1


def test_the_release_after_a_failed_one_is_installed(host: FakeHost, store: StateStore) -> None:
    host.broken = {"healthy b"}
    update(host, store, now=NOW)
    host.newest = C

    assert update(host, store, now=NOW + 120) is Outcome.INSTALLED

    assert store.load().previous == A.commit


def test_rollback_never_runs_a_down_migration(host: FakeHost, store: StateStore) -> None:
    host.broken = {"healthy b"}
    update(host, store, now=NOW)
    host.broken = set()
    host.newest = C
    update(host, store, now=NOW)
    rollback(host, store)

    assert [call for call in host.calls if call.startswith("migrate")] == ["migrate b", "migrate c"]
    assert running(host) == "a"


def test_when_the_old_release_does_not_come_back_it_is_tried_until_it_does(
    host: FakeHost, store: StateStore
) -> None:
    host.broken = {"healthy"}

    assert update(host, store, now=NOW) is Outcome.BROKEN
    assert update(host, store, now=NOW + 120) is Outcome.BROKEN
    assert len(host.messages) == 1
    host.broken = set()
    assert update(host, store, now=NOW + 240) is Outcome.RESTORED

    assert running(host) == "a"
    assert len(host.messages) == 2
    assert store.load().attempt is None


def test_a_fixed_release_gets_through_when_the_old_one_cannot_come_back(
    host: FakeHost, store: StateStore
) -> None:
    host.broken = {"healthy a", "healthy b"}
    update(host, store, now=NOW)
    host.newest = C

    assert update(host, store, now=NOW + 120) is Outcome.INSTALLED

    assert store.load().current == C.commit


# --- the first release -----------------------------------------------------------------------


def test_the_first_release_has_nothing_to_back_up(host: FakeHost, tmp_path: Path) -> None:
    host.data = False
    store = StateStore(tmp_path / "state.json")

    assert update(host, store, now=NOW) is Outcome.INSTALLED

    assert "backup" not in host.calls
    assert not store.load().fresh


def test_a_first_release_that_failed_does_not_block_the_next_one(
    host: FakeHost, tmp_path: Path
) -> None:
    host.data = False
    host.broken = {"healthy b"}
    store = StateStore(tmp_path / "state.json")
    assert update(host, store, now=NOW) is Outcome.FAILED
    assert host.data
    host.newest = C

    assert update(host, store, now=NOW + 120) is Outcome.INSTALLED

    assert "backup" not in host.calls


def test_data_of_unknown_origin_is_backed_up_although_nothing_was_installed(
    host: FakeHost, tmp_path: Path
) -> None:
    update(host, StateStore(tmp_path / "state.json"), now=NOW)

    assert "backup" in host.calls


def test_data_that_disappeared_is_not_a_first_release(host: FakeHost, store: StateStore) -> None:
    host.data = False

    assert update(host, store, now=NOW) is Outcome.POSTPONED

    assert "start b" not in host.calls
    assert "data volume" in host.messages[0]


def test_an_unreadable_docker_is_not_a_first_release(host: FakeHost, tmp_path: Path) -> None:
    host.data = False
    host.broken = {"has_data"}

    assert update(host, StateStore(tmp_path / "s.json"), now=NOW) is Outcome.POSTPONED

    assert "start b" not in host.calls


# --- power loss ------------------------------------------------------------------------------


@pytest.mark.parametrize("step", ["pull b", "backup", "migrate b", "start b"])
@pytest.mark.parametrize("works", [True, False])
def test_restart_after_power_loss_finishes_or_rolls_back(
    host: FakeHost, store: StateStore, step: str, *, works: bool
) -> None:
    host.power_loss_at = step
    with pytest.raises(PowerLoss):
        update(host, store, now=NOW)
    host.reboot()
    host.broken = set() if works else {"healthy b"}

    outcome = update(host, store, now=NOW + 300)

    assert outcome is (Outcome.INSTALLED if works else Outcome.WENT_BACK)
    assert running(host) == ("b" if works else "a")
    assert store.load().attempt is None


def test_an_interrupted_migration_does_not_wait_for_a_second_backup(
    host: FakeHost, store: StateStore
) -> None:
    host.power_loss_at = "migrate b"
    with pytest.raises(PowerLoss):
        update(host, store, now=NOW)
    host.reboot()
    host.broken = {"backup"}  # the container of Postgres was being replaced

    assert update(host, store, now=NOW + 300) is Outcome.INSTALLED


def test_a_release_that_takes_the_server_down_every_time_is_given_up(
    host: FakeHost, store: StateStore
) -> None:
    for _ in range(2):
        host.power_loss_at = "start b"
        with pytest.raises(PowerLoss):
            update(host, store, now=NOW)
        host.reboot()

    assert update(host, store, now=NOW + 600) is Outcome.WENT_BACK

    assert "start b" not in host.calls
    assert store.load().failed == {B.commit}


def test_power_loss_while_going_back_goes_back_again(host: FakeHost, store: StateStore) -> None:
    host.broken = {"healthy b"}
    host.power_loss_at = "start a"
    with pytest.raises(PowerLoss):
        update(host, store, now=NOW)
    host.reboot()

    assert update(host, store, now=NOW + 300) is Outcome.RESTORED

    assert "start b" not in host.calls
    assert running(host) == "a"


@pytest.mark.parametrize("paused", [True, False])
def test_a_reboot_brings_the_secrets_back(
    host: FakeHost, store: StateStore, *, paused: bool
) -> None:
    """They were in memory only, so the containers cannot start again by themselves."""
    host.newest = A
    store.save(replace(store.load(), paused=paused))
    host.reboot()

    assert update(host, store, now=NOW) is Outcome.RESTORED

    assert host.calls[:4] == ["pull a", "decrypt a", "start a", "healthy a"]
    assert host.messages == []


# --- by hand ---------------------------------------------------------------------------------


@pytest.fixture
def on_b(host: FakeHost, store: StateStore) -> StateStore:
    update(host, store, now=NOW)
    host.calls.clear()
    return store


def test_manual_rollback_pauses_updates(host: FakeHost, on_b: StateStore) -> None:
    assert rollback(host, on_b) is Outcome.INSTALLED

    state = on_b.load()
    assert (state.current, state.previous, state.paused) == (A.commit, B.commit, True)
    host.newest = C
    assert update(host, on_b, now=NOW + 120) is Outcome.PAUSED
    assert running(host) == "a"


def test_updates_resumed_after_a_rollback_wait_for_a_newer_release(
    host: FakeHost, on_b: StateStore
) -> None:
    rollback(host, on_b)
    resume(on_b)

    assert update(host, on_b, now=NOW + 120) is Outcome.SKIPPED
    host.newest = C
    assert update(host, on_b, now=NOW + 240) is Outcome.INSTALLED


def test_a_failed_release_can_be_allowed_again(host: FakeHost, on_b: StateStore) -> None:
    rollback(host, on_b)
    resume(on_b, retry=True)

    assert update(host, on_b, now=NOW + 120) is Outcome.INSTALLED

    assert on_b.load().current == B.commit


def test_rollback_to_a_named_commit(host: FakeHost, on_b: StateStore) -> None:
    host.newest = C
    update(host, on_b, now=NOW)

    rollback(host, on_b, to=A.commit[:7])

    assert running(host) == "a"
    assert on_b.load().failed == {C.commit}


def test_going_to_a_release_by_hand_forgets_that_it_failed(
    host: FakeHost, on_b: StateStore
) -> None:
    rollback(host, on_b)

    rollback(host, on_b, to=B.commit)

    assert B.commit not in on_b.load().failed


@pytest.mark.parametrize(
    ("to", "reason"),
    [(C.commit, "never ran here"), (B.commit, "runs already"), ("", "marked as failed")],
)
def test_rollback_refuses_what_it_cannot_do(
    host: FakeHost, on_b: StateStore, to: str, reason: str
) -> None:
    on_b.save(replace(on_b.load(), failed=frozenset({A.commit})))

    with pytest.raises(DeployError, match=reason):
        rollback(host, on_b, to=to)

    assert host.calls == []
    assert not on_b.load().paused


def test_rollback_without_an_earlier_release_is_refused(host: FakeHost, store: StateStore) -> None:
    with pytest.raises(DeployError, match="no earlier release"):
        rollback(host, store)


def test_a_rollback_that_fails_keeps_what_was_running(host: FakeHost, on_b: StateStore) -> None:
    host.broken = {"healthy a"}

    assert rollback(host, on_b) is Outcome.WENT_BACK

    assert running(host) == "b"
    assert on_b.load().current == B.commit
    assert on_b.load().paused


def test_an_interrupted_rollback_is_finished_without_a_migration(
    host: FakeHost, on_b: StateStore
) -> None:
    host.power_loss_at = "start a"
    with pytest.raises(PowerLoss):
        rollback(host, on_b)
    host.reboot()

    assert update(host, on_b, now=NOW + 300) is Outcome.INSTALLED

    assert on_b.load().current == A.commit
    assert on_b.load().paused
    assert not [call for call in host.calls if call.startswith("migrate")]


def test_rollback_out_of_an_interrupted_deploy_returns_to_the_running_release(
    host: FakeHost, store: StateStore
) -> None:
    host.power_loss_at = "start b"
    with pytest.raises(PowerLoss):
        update(host, store, now=NOW)
    host.power_loss_at = ""

    assert rollback(host, store) is Outcome.INSTALLED

    assert running(host) == "a"
    state = store.load()
    assert (state.current, state.previous) == (A.commit, None)
    assert state.failed == {B.commit}


def test_rollback_leaves_a_release_that_no_longer_comes_up(
    host: FakeHost, on_b: StateStore
) -> None:
    host.newest = B
    host.broken = {"healthy b"}
    host.in_memory.clear()
    assert update(host, on_b, now=NOW + 120) is Outcome.BROKEN

    assert rollback(host, on_b) is Outcome.INSTALLED

    assert on_b.load().current == A.commit


def test_a_pause_stops_updates(host: FakeHost, store: StateStore) -> None:
    pause(store)

    assert update(host, store, now=NOW) is Outcome.PAUSED

    assert host.calls == []


# --- state and lock --------------------------------------------------------------------------


def test_the_state_survives_a_round_trip(host: FakeHost, store: StateStore) -> None:
    host.power_loss_at = "start b"
    with pytest.raises(PowerLoss):
        update(host, store, now=NOW)

    assert store.path.stat().st_mode & 0o777 == 0o600
    store.save(state := store.load())
    assert store.load() == state
    assert state.attempt is not None
    assert [path.name for path in store.path.parent.iterdir()] == ["state.json"]


@pytest.mark.parametrize("text", ["", "{", "[]", '{"current": 1}', '{"surprise": 1}', "{}"])
def test_a_damaged_state_is_not_taken_for_a_new_server(tmp_path: Path, text: str) -> None:
    store = StateStore(tmp_path / "state.json")
    store.path.write_text(text, encoding="utf-8")

    with pytest.raises(DeployError, match=r"state\.json"):
        store.load()


def test_second_deploy_waits_for_the_lock_and_exits(tmp_path: Path) -> None:
    waited: list[float] = []
    sleep: Callable[[float], None] = waited.append

    with (
        exclusive(tmp_path, wait=3, sleep=sleep),
        pytest.raises(DeployError, match="another deploy"),
        exclusive(tmp_path, wait=3, sleep=sleep),
    ):
        pytest.fail("two deploys at the same time")

    assert sum(waited) >= 3
    with exclusive(tmp_path, wait=0):
        pass


def test_a_release_can_be_deployed_directly(host: FakeHost, store: StateStore) -> None:
    assert deploy(C, host, store, now=NOW) is Outcome.INSTALLED

    assert store.load().current == C.commit
