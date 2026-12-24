"""`make backup-pull` with a server that is only a folder."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from hub_backup import Report
from hub_tools import backup_pull
from hub_tools.backup_pull import MAX_DELETED, PullError, pull

NOW = datetime(2026, 12, 24, 3, 0, tzinfo=UTC)
NAMES = [f"hub-{NOW - timedelta(days=age):%Y%m%dT%H%M%SZ}-daily.tar" for age in range(16)]


class FakeServer:
    def __init__(self, names: list[str]) -> None:
        self.names = names
        self.fetched: list[str] = []

    def list(self) -> list[str]:
        return [*self.names, ".hub-x.part", "../../evil"]

    def fetch(self, name: str, destination: Path) -> None:
        self.fetched.append(name)
        destination.write_text(name, encoding="utf-8")


@pytest.fixture(autouse=True)
def _checksums(monkeypatch: pytest.MonkeyPatch) -> None:
    def verify(path: Path) -> Report:
        bad = "damaged" in path.read_text(encoding="utf-8")
        return Report(name=path.name, problems=("damaged",) if bad else ())

    monkeypatch.setattr(backup_pull, "verify", verify)


def names_in(directory: Path) -> set[str]:
    return {path.name for path in directory.iterdir()}


def test_only_missing_backups_are_fetched(tmp_path: Path) -> None:
    (tmp_path / NAMES[1]).touch()
    server = FakeServer(NAMES[:3])

    assert pull(server, tmp_path, now=NOW) is None

    assert set(server.fetched) == {NAMES[0], NAMES[2]}
    assert names_in(tmp_path) == set(NAMES[:3])


def test_the_same_number_is_kept_as_on_the_server(tmp_path: Path) -> None:
    (tmp_path / NAMES[15]).touch()
    (tmp_path / "mine.txt").touch()

    pull(FakeServer(NAMES[:14]), tmp_path, now=NOW)

    assert names_in(tmp_path) == {*NAMES[:14], "mine.txt"}


def test_a_damaged_copy_is_not_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / NAMES[15]).touch()
    monkeypatch.setattr(
        FakeServer, "fetch", lambda _self, _name, to: to.write_text("damaged", encoding="utf-8")
    )

    with pytest.raises(PullError, match="damaged"):
        pull(FakeServer(NAMES[:14]), tmp_path, now=NOW)

    assert names_in(tmp_path) == {NAMES[15]}


def test_a_server_that_stopped_making_backups_is_reported(tmp_path: Path) -> None:
    warning = pull(FakeServer(NAMES[2:4]), tmp_path, now=NOW)

    assert warning is not None
    assert "48 hours old" in warning


def test_names_from_the_future_do_not_push_out_good_backups(tmp_path: Path) -> None:
    """Whoever took over the server chooses the names there."""
    for name in NAMES[:14]:
        (tmp_path / name).touch()
    future = [f"hub-2999010{day}T000000Z-daily.tar" for day in range(1, 10)]
    server = FakeServer([*future, "hub-20261399T000000Z-daily.tar"])

    warning = pull(server, tmp_path, now=NOW)

    assert names_in(tmp_path) == set(NAMES[:14])
    assert server.fetched == []
    assert warning is not None
    assert "future" in warning


def test_a_future_copy_from_an_earlier_run_does_not_hide_an_old_backup(tmp_path: Path) -> None:
    (tmp_path / "hub-29990101T000000Z-daily.tar").touch()

    warning = pull(FakeServer(NAMES[2:4]), tmp_path, now=NOW)

    assert warning is not None
    assert "48 hours old" in warning


def test_a_clock_that_is_a_little_ahead_is_accepted(tmp_path: Path) -> None:
    ahead = f"hub-{NOW + timedelta(minutes=5):%Y%m%dT%H%M%SZ}-daily.tar"

    assert pull(FakeServer([ahead]), tmp_path, now=NOW) is None

    assert names_in(tmp_path) == {ahead}


def test_one_run_deletes_only_a_few_backups(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = NAMES[1:15]
    for name in good:
        (tmp_path / name).touch()
    planted = [f"hub-20261224T0200{second:02}Z-daily.tar" for second in range(14)]

    pull(FakeServer(planted), tmp_path, now=NOW)

    left = names_in(tmp_path) & set(good)
    assert left == set(good[:-MAX_DELETED])  # the oldest go first
    assert f"{len(left)} old backups" in capsys.readouterr().err


def test_a_host_that_looks_like_an_option_is_refused(tmp_path: Path) -> None:
    assert backup_pull.main(["--host=-oProxyCommand=x", "--to", str(tmp_path)]) == 1
