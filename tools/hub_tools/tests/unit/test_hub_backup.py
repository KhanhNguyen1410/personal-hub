"""The backup script of the server, with fake `age`, `docker` and `rclone` programs."""

import http.client
import io
import json
import stat
import subprocess
import sys
import tarfile
import urllib.error
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import IO, Any, Final

import pytest

import hub_backup
from hub_backup import (
    BackupError,
    Config,
    DirectoryTarget,
    DockerSource,
    Job,
    RcloneTarget,
    create_backup,
    expired,
    load_config,
    run,
    send_telegram,
    staleness,
    verify,
)

SCRIPT: Final = Path(hub_backup.__file__)
NOW: Final = datetime(2026, 12, 24, 2, 15, tzinfo=UTC)
NAME: Final = "hub-20261224T021500Z-daily.tar"
# Built here so that no scanner takes it for a real token.
TOKEN: Final = ":".join(["123456", "fake" * 8])

type Install = Callable[[str, str], None]


class FakeSource:
    """Writes known bytes and remembers the order. `fail_on` names a step that breaks half-way."""

    def __init__(self, *, fail_on: str = "", empty: str = "") -> None:
        self.steps: list[str] = []
        self._fail_on = fail_on
        self._empty = empty  # a database without any table

    def _write(self, step: str, out: IO[bytes]) -> None:
        self.steps.append(step)
        out.write(f"clear text of {step}".encode())
        if step == self._fail_on:
            message = f"{step} broke"
            raise BackupError(message)

    def dump(self, database: str, out: IO[bytes]) -> dict[str, int]:
        self._write(database, out)
        return {} if database == self._empty else {"public.t": len(self.steps)}

    def documents(self, out: IO[bytes]) -> None:
        self._write("documents", out)


class BrokenTarget(DirectoryTarget):
    def put(self, source: Path) -> Path:
        message = f"no room for {source.name}"
        raise BackupError(message)


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Install:
    """Put a shell script on PATH under the name of a real program."""
    programs = tmp_path / "bin"
    programs.mkdir()
    monkeypatch.setenv("PATH", str(programs), prepend=":")

    def write(name: str, body: str) -> None:
        path = programs / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    # `age --encrypt --recipients-file R --output FILE`: "encrypts" by swapping the case.
    write("age", "exec tr 'a-zA-Z' 'A-Za-z' > \"$5\"")
    return write


@pytest.fixture
def store(tmp_path: Path) -> DirectoryTarget:
    (tmp_path / "store").mkdir()
    return DirectoryTarget(tmp_path / "store")


def job(tmp_path: Path, source: FakeSource | None = None, *, kind: str = "daily") -> Job:
    work = tmp_path / "work"
    work.mkdir(exist_ok=True)
    recipients = tmp_path / "recipients.txt"
    return Job(source=source or FakeSource(), recipients=recipients, work=work, kind=kind)


def left_behind(tmp_path: Path) -> list[str]:
    return [path.name for path in (tmp_path / "work").iterdir() if path.name != "lock"]


@pytest.mark.usefixtures("install")
def test_dump_is_taken_before_the_files(tmp_path: Path, store: DirectoryTarget) -> None:
    source = FakeSource()

    create_backup(store, now=NOW, job=job(tmp_path, source))

    assert source.steps == ["hub", "temporal", "temporal_visibility", "documents"]


@pytest.mark.usefixtures("install")
def test_a_backup_holds_every_part_encrypted(tmp_path: Path, store: DirectoryTarget) -> None:
    stored = create_backup(store, now=NOW, job=job(tmp_path))

    assert stored == store.directory / NAME
    assert verify(stored).ok
    assert stat.S_IMODE(stored.stat().st_mode) == 0o640
    with tarfile.open(stored) as tar:
        assert set(tar.getnames()) == {*hub_backup.MEMBERS, "manifest.json"}
    assert b"clear text" not in stored.read_bytes()
    assert left_behind(tmp_path) == []


@pytest.mark.usefixtures("install")
@pytest.mark.parametrize("step", ["hub", "temporal_visibility", "documents"])
def test_a_source_that_breaks_half_way_stores_nothing(
    tmp_path: Path, store: DirectoryTarget, step: str
) -> None:
    with pytest.raises(BackupError, match=f"{step} broke"):
        create_backup(store, now=NOW, job=job(tmp_path, FakeSource(fail_on=step)))

    assert store.list() == []
    assert left_behind(tmp_path) == []


def test_full_disk_leaves_no_half_backup(
    tmp_path: Path, store: DirectoryTarget, install: Install
) -> None:
    install("age", 'head -c 5 > "$5"; echo "write: no space left on device" >&2; exit 1')

    with pytest.raises(BackupError, match="no space left on device"):
        create_backup(store, now=NOW, job=job(tmp_path))

    assert store.list() == []
    assert left_behind(tmp_path) == []


@pytest.mark.usefixtures("install")
def test_a_full_target_keeps_no_partial_copy(
    tmp_path: Path, store: DirectoryTarget, monkeypatch: pytest.MonkeyPatch
) -> None:
    def half_copy(_source: Path, destination: Path) -> None:
        destination.write_bytes(b"half")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("shutil.copyfile", half_copy)

    with pytest.raises(BackupError, match="No space left on device"):
        create_backup(store, now=NOW, job=job(tmp_path))

    assert store.list() == []


def names(count: int, kind: str = "daily") -> list[str]:
    days = (NOW - timedelta(days=age) for age in range(1, count + 1))
    return [f"hub-{day:%Y%m%dT%H%M%SZ}-{kind}.tar" for day in days]


@pytest.mark.usefixtures("install")
def test_fifteenth_backup_is_the_only_one_deleted(tmp_path: Path, store: DirectoryTarget) -> None:
    earlier = names(14)
    for name in [*earlier, "notes.txt"]:
        (store.directory / name).touch()

    run(store, now=NOW, job=job(tmp_path))

    assert set(store.list()) == {NAME, "notes.txt", *earlier[:-1]}


def test_deploy_backups_do_not_push_out_the_daily_ones() -> None:
    daily, deploys = names(14), names(20, "deploy")

    assert set(expired([*daily, *deploys])) == set(deploys[14:])


@pytest.mark.usefixtures("install")
def test_failed_upload_deletes_nothing(tmp_path: Path, store: DirectoryTarget) -> None:
    before = names(20)
    for name in before:
        (store.directory / name).touch()

    with pytest.raises(BackupError, match="no room"):
        run(BrokenTarget(store.directory), now=NOW, job=job(tmp_path))

    assert set(store.list()) == set(before)


@pytest.mark.usefixtures("install")
@pytest.mark.parametrize("database", ["hub", "temporal", "temporal_visibility"])
def test_a_database_without_any_table_is_not_a_backup(
    tmp_path: Path, store: DirectoryTarget, database: str
) -> None:
    """It would push out a good one every day, and only a restore would show it."""
    before = names(20)
    for name in before:
        (store.directory / name).touch()

    with pytest.raises(BackupError, match=f"{database} .*no table"):
        run(store, now=NOW, job=job(tmp_path, FakeSource(empty=database)))

    assert set(store.list()) == set(before)
    assert left_behind(tmp_path) == []


@pytest.mark.usefixtures("install")
def test_old_backups_that_cannot_be_deleted_do_not_fail_the_new_one(
    tmp_path: Path, store: DirectoryTarget, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in names(14):
        (store.directory / name).mkdir()  # `unlink` refuses a directory

    stored = run(store, now=NOW, job=job(tmp_path))

    assert verify(stored).ok
    assert "old backups were not deleted" in capsys.readouterr().err


@pytest.mark.usefixtures("install")
def test_what_a_power_loss_left_is_removed(tmp_path: Path, store: DirectoryTarget) -> None:
    todo = job(tmp_path)
    (todo.work / "backup-old").mkdir()
    (store.directory / ".hub-20261201T021500Z-daily.tar.part").touch()

    run(store, now=NOW, job=todo)

    assert store.list() == [NAME]
    assert left_behind(tmp_path) == []


@pytest.mark.usefixtures("install")
def test_a_second_backup_waits_and_gives_up(
    tmp_path: Path, store: DirectoryTarget, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hub_backup, "LOCK_WAIT_SECONDS", 0)
    todo = job(tmp_path)

    with (
        hub_backup.exclusive(todo.work),
        pytest.raises(BackupError, match="another backup is still running"),
    ):
        run(store, now=NOW, job=todo)

    assert store.list() == []


# --- maintenance -----------------------------------------------------------------------------


@pytest.fixture
def restoring(tmp_path: Path, install: Install) -> Path:
    """A server in maintenance. Returns its config file."""
    install("docker", f'touch "{tmp_path}/docker-was-called"; exit 1')
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "maintenance").touch()
    return config_file(tmp_path)


@pytest.mark.usefixtures("store")
def test_the_timer_makes_no_backup_of_a_database_that_is_being_restored(
    tmp_path: Path, restoring: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert hub_backup.main(["--config", str(restoring), "run"]) == 0

    assert "maintenance" in capsys.readouterr().err
    assert not (tmp_path / "docker-was-called").exists()


@pytest.mark.usefixtures("store")
def test_a_deploy_is_told_that_there_is_no_backup(
    restoring: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert hub_backup.main(["--config", str(restoring), "run", "--kind", "deploy"]) == 1

    assert "maintenance" in capsys.readouterr().err


@pytest.mark.usefixtures("store")
def test_a_long_maintenance_still_raises_the_alarm(
    restoring: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(hub_backup, "send_telegram", lambda text, **_: sent.append(text))

    assert hub_backup.main(["--config", str(restoring), "check-age"]) == 1

    assert len(sent) == 1


def test_not_knowing_about_a_maintenance_is_an_error(tmp_path: Path) -> None:
    (tmp_path / "work").write_text("not a directory", encoding="utf-8")

    with pytest.raises(BackupError, match="cannot tell"):
        hub_backup.in_maintenance(tmp_path / "work")


@pytest.mark.usefixtures("install")
def test_maintenance_begins_and_ends(tmp_path: Path, store: DirectoryTarget) -> None:
    todo = job(tmp_path)

    hub_backup.begin_maintenance(todo.work)
    hub_backup.begin_maintenance(todo.work)
    with pytest.raises(hub_backup.MaintenanceError):
        run(store, now=NOW, job=todo)
    hub_backup.end_maintenance(todo.work)

    assert run(store, now=NOW, job=todo).name == NAME


# --- verify ----------------------------------------------------------------------------------


def rewrite(path: Path, change: Callable[[str, bytes], bytes | None]) -> None:
    """Copy the tar over itself with changed members; `None` drops one."""
    with tarfile.open(path) as tar:
        parts = {item.name: tar.extractfile(item).read() for item in tar}  # type: ignore[union-attr]
    with tarfile.open(path, "w") as tar:
        for name, data in parts.items():
            if (changed := change(name, data)) is not None:
                info = tarfile.TarInfo(name)
                info.size = len(changed)
                tar.addfile(info, io.BytesIO(changed))


@pytest.mark.usefixtures("install")
def test_a_changed_byte_is_noticed(tmp_path: Path, store: DirectoryTarget) -> None:
    stored = create_backup(store, now=NOW, job=job(tmp_path))
    rewrite(stored, lambda name, data: b"X" + data[1:] if name == "temporal.dump.age" else data)

    assert verify(stored).problems == ("temporal.dump.age does not match its checksum",)


@pytest.mark.usefixtures("install")
def test_a_missing_part_is_noticed(tmp_path: Path, store: DirectoryTarget) -> None:
    stored = create_backup(store, now=NOW, job=job(tmp_path))
    rewrite(stored, lambda name, data: None if name == "documents.tar.age" else data)

    assert verify(stored).problems == ("documents.tar.age is missing",)


@pytest.mark.usefixtures("install")
def test_a_truncated_backup_is_noticed(tmp_path: Path, store: DirectoryTarget) -> None:
    stored = create_backup(store, now=NOW, job=job(tmp_path))
    stored.write_bytes(stored.read_bytes()[:3000])

    assert not verify(stored).ok


def test_a_file_that_is_no_backup_is_refused(tmp_path: Path) -> None:
    path = tmp_path / NAME
    path.write_text("nonsense", encoding="utf-8")

    assert not verify(path).ok


# --- docker and rclone -----------------------------------------------------------------------


def test_a_missing_volume_is_not_backed_up_as_empty(tmp_path: Path, install: Install) -> None:
    install("docker", 'case "$1" in volume) echo "no such volume" >&2; exit 1;; esac')
    source = DockerSource(container="c", volume="typo")

    with (tmp_path / "out").open("wb") as out, pytest.raises(BackupError, match="no such volume"):
        source.documents(out)


def test_a_database_that_cannot_be_read_says_why(tmp_path: Path, install: Install) -> None:
    install("docker", 'echo "FATAL: database is gone" >&2; exit 2')
    source = DockerSource(container="c", volume="v")

    with (tmp_path / "out").open("wb") as out, pytest.raises(BackupError, match="database is gone"):
        source.dump("hub", out)


def test_rclone_gets_whole_files_and_its_own_config(tmp_path: Path, install: Install) -> None:
    log = tmp_path / "log"
    install("rclone", f'echo "$@" >> "{log}"; [ "$3" != lsf ] || printf "a.tar\\nb.tar\\n"')
    target = RcloneTarget(remote="s3:bucket/hub", config=Path("/etc/hub/rclone.conf"))

    stored = target.put(tmp_path / NAME)
    listed = target.list()
    target.delete("a.tar")

    assert str(stored) == f"s3:bucket/hub/{NAME}"
    assert listed == ["a.tar", "b.tar"]
    assert log.read_text(encoding="utf-8").splitlines() == [
        f"--config /etc/hub/rclone.conf copyto {tmp_path / NAME} s3:bucket/hub/{NAME}",
        "--config /etc/hub/rclone.conf lsf --files-only s3:bucket/hub",
        "--config /etc/hub/rclone.conf deletefile s3:bucket/hub/a.tar",
    ]


# --- age and alert ---------------------------------------------------------------------------


@pytest.mark.parametrize(("hours", "stale"), [(26, False), (27, True)])
def test_a_backup_older_than_26_hours_is_reported(hours: int, stale: bool) -> None:  # noqa: FBT001
    problem = staleness([NAME, *names(3)], now=NOW + timedelta(hours=hours))

    assert (problem is not None) is stale


def test_no_backup_at_all_is_reported() -> None:
    assert staleness(["notes.txt"], now=NOW) == "there is no backup at all"


def config_file(tmp_path: Path, **changes: object) -> Path:
    (tmp_path / "token").write_text(f"{TOKEN}\n", encoding="utf-8")
    (tmp_path / "chat").write_text("42\n", encoding="utf-8")
    values: dict[str, object] = {
        "target": str(tmp_path / "store"),
        "work_dir": str(tmp_path / "work"),
        "bot_token_file": str(tmp_path / "token"),
        "chat_id_file": str(tmp_path / "chat"),
        **changes,
    }
    path = tmp_path / "backup.toml"
    path.write_text(
        "\n".join(f"{key} = {json.dumps(value)}" for key, value in values.items()), encoding="utf-8"
    )
    return path


@pytest.mark.usefixtures("store")
def test_an_old_backup_sends_an_alert_and_fails_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[str, bytes]] = []

    def answer(url: str, *, data: bytes, timeout: float) -> io.BytesIO:
        assert timeout > 0
        sent.append((url, data))
        return io.BytesIO()

    monkeypatch.setattr("urllib.request.urlopen", answer)

    code = hub_backup.main(["--config", str(config_file(tmp_path)), "check-age"])

    assert code == 1
    [(url, body)] = sent
    assert url == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert b"chat_id=42" in body
    assert b"no+backup+at+all" in body


def test_a_refused_alert_does_not_show_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_file(tmp_path)

    def refuse(url: str, **_: Any) -> None:
        raise urllib.error.HTTPError(url, 401, "Unauthorized", None, None)  # type: ignore[arg-type]

    monkeypatch.setattr("urllib.request.urlopen", refuse)

    with pytest.raises(BackupError) as error:
        send_telegram("x", token_file=tmp_path / "token", chat_id_file=tmp_path / "chat")

    assert str(error.value) == "Telegram answered 401"


def test_an_answer_that_is_not_http_is_a_failed_alert(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_file(tmp_path)

    def garble(_url: str, **_: Any) -> None:
        raise http.client.BadStatusLine("nonsense")

    monkeypatch.setattr("urllib.request.urlopen", garble)

    with pytest.raises(BackupError, match="cannot reach Telegram") as error:
        send_telegram("x", token_file=tmp_path / "token", chat_id_file=tmp_path / "chat")

    assert TOKEN not in str(error.value)


def test_a_file_without_a_token_is_named_not_quoted(tmp_path: Path) -> None:
    config_file(tmp_path)
    (tmp_path / "token").write_text("two\nlines", encoding="utf-8")

    with pytest.raises(BackupError) as error:
        send_telegram("x", token_file=tmp_path / "token", chat_id_file=tmp_path / "chat")

    assert "lines" not in str(error.value)


# --- config and command line -----------------------------------------------------------------


def test_defaults_name_the_staging_project() -> None:
    source = Config().job("daily").source

    assert source == DockerSource(
        container="personal-hub-staging-postgres-1", volume="personal-hub-staging_learning_files"
    )


def test_the_target_is_a_directory_or_an_rclone_remote() -> None:
    remote = Config(target="rclone:s3:bucket/hub", rclone_config="/c").open_target()

    assert Config(target="/srv/b").open_target() == DirectoryTarget(Path("/srv/b"))
    assert remote == RcloneTarget(remote="s3:bucket/hub", config=Path("/c"))


@pytest.mark.parametrize("wrong", [{"keep": 0}, {"keep": "14"}, {"typo": "x"}])
def test_a_wrong_setting_is_refused(tmp_path: Path, wrong: dict[str, object]) -> None:
    with pytest.raises(BackupError, match="wrong setting"):
        load_config(config_file(tmp_path, **wrong))


def test_a_config_that_was_asked_for_must_exist(tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="cannot read"):
        load_config(tmp_path / "absent.toml")


def test_a_failed_backup_exits_with_1(tmp_path: Path) -> None:
    config = config_file(tmp_path, target=str(tmp_path / "absent"), project="hub-test-absent")

    result = subprocess.run(
        [sys.executable, SCRIPT, "--config", config, "run", "--kind", "deploy"],
        check=False,
        capture_output=True,
        text=True,
        env={"PATH": str(tmp_path)},
    )

    assert result.returncode == 1
    assert result.stderr.startswith("hub-backup: ")
    assert "Traceback" not in result.stderr


def test_a_stopped_backup_cleans_up(tmp_path: Path, install: Install) -> None:
    install("docker", f'touch "{tmp_path}/started"; exec sleep 30')
    config = config_file(tmp_path)
    process = subprocess.Popen([sys.executable, SCRIPT, "--config", config, "run"])
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            process.wait(timeout=2)
        assert (tmp_path / "started").exists()

        process.terminate()

        assert process.wait(timeout=20) == hub_backup.TERMINATED
        assert left_behind(tmp_path) == []
    finally:
        process.kill()
