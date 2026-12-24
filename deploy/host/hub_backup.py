#!/usr/bin/env python3
"""Back up the databases and the documents of one Hub environment (spec §12.2, ADR-008).

Runs on the server with its own Python (3.12 or later) and nothing but the standard library. It
calls `docker`, `age` and, for a remote target, `rclone`.

A backup is one tar file. Its members are encrypted one by one, and a readable manifest holds their
checksums, so any copy can be checked without the private key. Clear text only ever goes through
pipes: neither the disk of the server nor the target sees it.
"""

import argparse
import contextlib
import fcntl
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import IO, Any, Final, Protocol, TypeVar

DATABASES: Final = ("hub", "temporal", "temporal_visibility")
# An empty database that exists while `make restore` replaces the others. Only a restore that got to
# its end drops it, so `hub_deploy.py reinstall` can tell half a restore from a whole one.
RESTORE_MARK: Final = "hub_restore_unfinished"
DOCUMENTS: Final = "documents.tar.age"
CONTENTS: Final = "contents.json.age"  # the row counts, to compare with after a restore
MANIFEST: Final = "manifest.json"
MEMBERS: Final = (*(f"{name}.dump.age" for name in DATABASES), DOCUMENTS, CONTENTS)
KINDS: Final = ("daily", "deploy")
NAME: Final = re.compile(r"hub-(\d{8}T\d{6}Z)-(daily|deploy)\.tar")
TIME_FORMAT: Final = "%Y%m%dT%H%M%SZ"
KEEP: Final = 14
MAX_AGE: Final = timedelta(hours=26)

DEFAULT_CONFIG: Final = Path("/etc/hub/backup.toml")
STEP_TIMEOUT_SECONDS: Final = 3600  # one dump, one copy of the documents, one upload
TELEGRAM_TIMEOUT_SECONDS: Final = 20
LOCK_WAIT_SECONDS: Final = 900
LOCK_POLL_SECONDS: Final = 1
AGE_EXIT_SECONDS: Final = 1  # it has already said why, it only has to exit
READ_BYTES: Final = 1024 * 1024
STAGING_PREFIX: Final = "backup-"
SHARED_WITH_GROUP: Final = 0o640  # encrypted: the group may fetch it (`make backup-pull`)
TERMINATED: Final = 128 + signal.SIGTERM
MAINTENANCE: Final = "maintenance"  # a file in the work directory; there is one during a restore
TELEGRAM_API: Final = "https://api.telegram.org"
BOT_TOKEN: Final = re.compile(r"\d+:[\w-]+")

# One line of JSON: {"schema.table": rows}. Also used on the restored side.
ROW_COUNTS_SQL: Final = """\
SELECT coalesce(json_object_agg(
    format('%I.%I', schemaname, tablename),
    (xpath('/row/n/text()', query_to_xml(
        format('SELECT count(*) AS n FROM %I.%I', schemaname, tablename), false, true, ''
    )))[1]::text::bigint
), '{}')
FROM pg_tables WHERE schemaname NOT IN ('pg_catalog', 'information_schema');
"""
# LEARN: pg_export_snapshot cho pg_dump nhìn đúng "ảnh chụp" mà phiên này đang giữ, nên số dòng đếm
# ở đây khớp tuyệt đối với dump dù service vẫn đang ghi. JAVA≈: hai connection chung một MVCC view.
SNAPSHOT_SQL: Final = (
    "SET lock_timeout = '60s';\n"
    "SET statement_timeout = '30min';\n"
    "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\n"
    "SELECT pg_export_snapshot();\n"
) + ROW_COUNTS_SQL

T = TypeVar("T")


class BackupError(Exception):
    """The backup was not made, or cannot be trusted."""


class MaintenanceError(BackupError):
    """The database is being replaced: a dump of it now would look like a good backup."""


class BackupTarget(Protocol):
    """Where finished backups are kept."""

    def put(self, source: Path) -> Path:
        """Store `source` under its own name, completely or not at all. Returns where it is."""

    def list(self) -> list[str]:
        """The names of everything stored, in any order."""

    def delete(self, name: str) -> None: ...


class Source(Protocol):
    """What is backed up. Both methods write clear bytes into `out`, which is a pipe."""

    def dump(self, database: str, out: IO[bytes]) -> dict[str, int]:
        """Write a dump and return the rows per table in that very dump."""

    def documents(self, out: IO[bytes]) -> None:
        """Write a tar of the uploaded files."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Job:
    source: Source
    recipients: Path  # age public keys, one per line
    work: Path
    kind: str = "daily"


@dataclass(frozen=True, slots=True, kw_only=True)
class Report:
    name: str
    problems: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


def _run(args: Sequence[str], *, stdout: IO[bytes] | int = subprocess.PIPE) -> bytes:
    """Run a command to its end. Its error output goes into the exception."""
    try:
        result = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=subprocess.PIPE,
            check=True,
            timeout=STEP_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as err:
        message = f"{args[0]} is not installed"
        raise BackupError(message) from err
    except subprocess.TimeoutExpired as err:
        message = f"{args[0]} took longer than {STEP_TIMEOUT_SECONDS} s"
        raise BackupError(message) from err
    except subprocess.CalledProcessError as err:
        message = f"{args[0]} failed: {err.stderr.decode(errors='replace').strip()}"
        raise BackupError(message) from err
    return result.stdout or b""


# --- names and retention ---------------------------------------------------------------------


def taken_at(name: str) -> datetime | None:
    """When a backup was made, or nothing when `name` is not one of ours."""
    match = NAME.fullmatch(name)
    if match is None:
        return None
    try:
        return datetime.strptime(match[1], TIME_FORMAT).replace(tzinfo=UTC)
    except ValueError:  # digits that are no date
        return None


def newest(names: Iterable[str]) -> str | None:
    return max((name for name in names if NAME.fullmatch(name)), default=None)


def expired(names: Iterable[str], *, keep: int = KEEP) -> list[str]:
    """The backups beyond the newest `keep` of their kind. Unknown names are never returned."""
    # WATCH: đếm riêng từng loại. Đếm chung thì một ngày deploy 14 lần sẽ đẩy hết bản hằng ngày đi.
    ours = sorted(name for name in set(names) if NAME.fullmatch(name))
    return [
        name
        for kind in KINDS
        for name in [name for name in ours if name.endswith(f"-{kind}.tar")][:-keep]
    ]


# --- targets ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DirectoryTarget:
    directory: Path

    def put(self, source: Path) -> Path:
        final, part = self.directory / source.name, self.directory / f".{source.name}.part"
        for stale in self.directory.glob(".hub-*.tar.part"):  # left by a power loss
            stale.unlink()
        try:
            shutil.copyfile(source, part)
            part.chmod(SHARED_WITH_GROUP)
            _sync(part)
            part.replace(final)
            _sync(self.directory)
        except OSError as err:
            message = f"cannot store {source.name} in {self.directory}: {err.strerror}"
            raise BackupError(message) from err
        finally:
            part.unlink(missing_ok=True)
        return final

    def list(self) -> list[str]:
        try:
            return [path.name for path in self.directory.iterdir()]
        except OSError as err:
            message = f"cannot read {self.directory}: {err.strerror}"
            raise BackupError(message) from err

    def delete(self, name: str) -> None:
        try:
            (self.directory / name).unlink(missing_ok=True)
        except OSError as err:
            message = f"cannot delete {name}: {err.strerror}"
            raise BackupError(message) from err


def _sync(path: Path) -> None:
    """Ask the disk to keep a file, or the names inside a directory, through a power loss."""
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


@dataclass(frozen=True, slots=True, kw_only=True)
class RcloneTarget:
    """Anything rclone reaches: `remote` is `<name in the rclone config>:<bucket>/<folder>`."""

    remote: str
    config: Path

    def put(self, source: Path) -> Path:
        stored = f"{self.remote}/{source.name}"
        self._rclone("copyto", str(source), stored)
        return Path(stored)

    def list(self) -> list[str]:
        return self._rclone("lsf", "--files-only", self.remote).decode().splitlines()

    def delete(self, name: str) -> None:
        self._rclone("deletefile", f"{self.remote}/{name}")

    def _rclone(self, *args: str) -> bytes:
        return _run(["rclone", "--config", str(self.config), *args])


# --- source ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class DockerSource:
    """The Postgres container and the documents volume of a Compose project."""

    container: str
    volume: str

    def dump(self, database: str, out: IO[bytes]) -> dict[str, int]:
        with self._snapshot(database) as (snapshot, rows):
            options = ["--format=custom", "--lock-wait-timeout=60s", f"--snapshot={snapshot}"]
            command = ["pg_dump", "--username=postgres", *options, database]
            _run(["docker", "exec", self.container, *command], stdout=out)
        return rows

    @contextlib.contextmanager
    def _snapshot(self, database: str) -> Iterator[tuple[str, dict[str, int]]]:
        psql = ["psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database]
        with subprocess.Popen(
            ["docker", "exec", "-i", self.container, *psql],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as session:
            try:
                snapshot, rows = _open_snapshot(session, database)
                # WATCH: phiên psql phải còn mở tới khi pg_dump xong; đóng sớm là mất snapshot.
                yield snapshot, rows
            finally:
                session.kill()  # it only read; leaving `with` would wait for it otherwise

    def documents(self, out: IO[bytes]) -> None:
        # WATCH: `docker run -v` tự tạo volume chưa có, nên gõ sai tên sẽ thành backup rỗng mà xanh.
        _run(["docker", "volume", "inspect", self.volume])
        # The image of the running Postgres is on the server already and has `tar`.
        inspect = ["docker", "inspect", "--format", "{{.Image}}", self.container]
        image = _run(inspect).decode().strip()
        mount = ["--network", "none", "--volume", f"{self.volume}:/documents:ro"]
        tar = ["-C", "/documents", "-cf", "-", "--exclude", "./.*.part", "."]
        _run(
            [
                "docker",
                "run",
                "--rm",
                "--pull",
                "never",
                *mount,
                "--entrypoint",
                "tar",
                image,
                *tar,
            ],
            stdout=out,
        )


def _open_snapshot(session: subprocess.Popen[str], database: str) -> tuple[str, dict[str, int]]:
    assert session.stdin is not None
    assert session.stdout is not None
    assert session.stderr is not None
    with contextlib.suppress(BrokenPipeError):  # the reason is on stderr, read below
        session.stdin.write(SNAPSHOT_SQL)
        session.stdin.flush()
    snapshot, rows = session.stdout.readline().strip(), session.stdout.readline()
    if not rows:
        message = f"cannot read database {database}: {session.stderr.read().strip()}"
        raise BackupError(message)
    return snapshot, json.loads(rows)


# --- one backup ------------------------------------------------------------------------------


@contextlib.contextmanager
def _encrypted(path: Path, recipients: Path) -> Iterator[IO[bytes]]:
    """A pipe into `age`, which writes only encrypted bytes to `path`."""
    args = ["age", "--encrypt", "--recipients-file", str(recipients), "--output", str(path)]
    try:
        process = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError as err:
        message = "age is not installed"
        raise BackupError(message) from err
    assert process.stdin is not None
    try:
        yield process.stdin
        _finish_age(process)
    except (BackupError, BrokenPipeError) as err:
        # When age stopped first (disk full), the writer only saw a broken pipe: report age.
        with contextlib.suppress(subprocess.TimeoutExpired):
            if process.wait(timeout=AGE_EXIT_SECONDS) != 0:
                raise _age_failure(process) from err
        raise
    finally:
        # WATCH: nguồn hỏng mà để age tự kết thúc thì nó đóng một file "hợp lệ" nhưng cụt.
        process.kill()
        with contextlib.suppress(BrokenPipeError):
            process.stdin.close()
        process.wait()
        if process.stderr is not None:
            process.stderr.close()


def _finish_age(process: subprocess.Popen[bytes]) -> None:
    assert process.stdin is not None
    process.stdin.close()
    try:
        code = process.wait(timeout=STEP_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as err:
        message = f"age took longer than {STEP_TIMEOUT_SECONDS} s"
        raise BackupError(message) from err
    if code != 0:
        message = "age stopped early"  # `_encrypted` replaces it with the reason
        raise BackupError(message)


def _age_failure(process: subprocess.Popen[bytes]) -> BackupError:
    detail = b"" if process.stderr is None or process.stderr.closed else process.stderr.read()
    return BackupError(f"age failed: {detail.decode(errors='replace').strip()}")


@dataclass(frozen=True, slots=True, kw_only=True)
class _Bundle:
    """The tar being written, and what the manifest will say about it."""

    tar: tarfile.TarFile
    directory: Path
    recipients: Path
    members: dict[str, dict[str, Any]] = field(default_factory=dict)

    def seal(self, name: str, write: Callable[[IO[bytes]], T]) -> T:
        path = self.directory / name
        with _encrypted(path, self.recipients) as out:
            result = write(out)
        with path.open("rb") as sealed:
            self.members[name] = {"sha256": _sha256(sealed), "bytes": path.stat().st_size}
        self.tar.add(path, arcname=name)
        path.unlink()  # so the disk holds one member twice at most, not the whole backup
        return result


def _sha256(stream: IO[bytes]) -> str:
    digest = hashlib.sha256()
    while block := stream.read(READ_BYTES):
        digest.update(block)
    return digest.hexdigest()


def _build(archive: Path, *, now: datetime, job: Job) -> None:
    with tarfile.open(archive, "w") as tar:
        bundle = _Bundle(tar=tar, directory=archive.parent, recipients=job.recipients)
        # WATCH: database trước, file sau. Upload ghi file rồi mới thêm dòng, nên mọi dòng có trong
        # dump đều đã có file lúc chép. Làm ngược lại thì dòng mới nhất trỏ vào file không có.
        rows = {
            database: bundle.seal(f"{database}.dump.age", _dumper(job.source, database))
            for database in DATABASES
        }
        if empty := [database for database, tables in rows.items() if not tables]:
            message = f"{', '.join(empty)} holds no table: that is a lost database, not a backup"
            raise BackupError(message)
        bundle.seal(DOCUMENTS, job.source.documents)
        contents = json.dumps({"rows": rows}).encode()
        bundle.seal(CONTENTS, lambda out: out.write(contents))
        manifest = {"format": 1, "created_at": now.isoformat(), "members": bundle.members}
        data = json.dumps(manifest, indent=2).encode()
        info = tarfile.TarInfo(MANIFEST)
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))


def _dumper(source: Source, database: str) -> Callable[[IO[bytes]], dict[str, int]]:
    return lambda out: source.dump(database, out)


def create_backup(target: BackupTarget, *, now: datetime, job: Job) -> Path:
    """Make one complete backup, check it, and only then hand it to `target`.

    Raises:
        BackupError: nothing was stored and nothing is left on the disk.
    """
    now = now.astimezone(UTC)
    name = f"hub-{now.strftime(TIME_FORMAT)}-{job.kind}.tar"
    try:
        with tempfile.TemporaryDirectory(prefix=STAGING_PREFIX, dir=job.work) as staging:
            archive = Path(staging) / name
            _build(archive, now=now, job=job)
            report = verify(archive)
            if not report.ok:
                message = f"the new backup is damaged: {'; '.join(report.problems)}"
                raise BackupError(message)
            return target.put(archive)
    except OSError as err:
        message = f"cannot write the backup: {err.strerror}"
        raise BackupError(message) from err


def verify(path: Path) -> Report:
    """Check a backup against its own manifest. Without a key: it cannot tell who made it."""
    try:
        with tarfile.open(path, "r:") as tar:
            found = {}
            for member in tar:
                stream = tar.extractfile(member)
                if stream is not None and member.name != MANIFEST:
                    found[member.name] = {"sha256": _sha256(stream), "bytes": member.size}
            manifest = tar.extractfile(MANIFEST)
            expected = json.load(manifest)["members"] if manifest is not None else {}
    except (OSError, tarfile.TarError, ValueError, KeyError, TypeError) as err:
        return Report(name=path.name, problems=(f"not a readable backup: {err}",))
    problems = [f"{name} is missing" for name in MEMBERS if name not in found]
    problems += [f"{name} is unexpected" for name in found if name not in MEMBERS]
    problems += [
        f"{name} does not match its checksum"
        for name, facts in found.items()
        if name in MEMBERS and expected.get(name) != facts
    ]
    return Report(name=path.name, problems=tuple(problems))


@contextlib.contextmanager
def exclusive(work: Path) -> Iterator[None]:
    """One backup at a time: the timer and a deploy may want one at the same moment."""
    try:
        work.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock = (work / "lock").open("w")
    except OSError as err:
        message = f"cannot use {work}: {err.strerror}"
        raise BackupError(message) from err
    with lock:
        deadline = time.monotonic() + LOCK_WAIT_SECONDS
        while not _locked(lock):
            if time.monotonic() > deadline:
                message = f"another backup is still running after {LOCK_WAIT_SECONDS} s"
                raise BackupError(message)
            time.sleep(LOCK_POLL_SECONDS)
        for stale in work.glob(f"{STAGING_PREFIX}*"):  # left by a power loss
            shutil.rmtree(stale, ignore_errors=True)
        yield


def _locked(lock: IO[str]) -> bool:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


# --- maintenance -----------------------------------------------------------------------------


def in_maintenance(work: Path) -> bool:
    """Whether a restore is going on. `hub_deploy.py` begins and ends it.

    Raises:
        BackupError: that cannot be told, which must never pass for "no".
    """
    # WATCH: không dùng Path.exists(): nó trả về False cả khi không đọc được thư mục.
    try:
        (work / MAINTENANCE).lstat()
    except FileNotFoundError:
        return False
    except OSError as err:
        message = f"cannot tell whether a restore is going on in {work}: {err.strerror}"
        raise BackupError(message) from err
    return True


def begin_maintenance(work: Path) -> None:
    """Returns when the mark would survive a power loss."""
    try:
        work.mkdir(mode=0o700, parents=True, exist_ok=True)
        (work / MAINTENANCE).touch()
        _sync(work)
    except OSError as err:
        message = f"cannot begin the maintenance in {work}: {err.strerror}"
        raise BackupError(message) from err


def end_maintenance(work: Path) -> None:
    try:
        (work / MAINTENANCE).unlink(missing_ok=True)
        _sync(work)
    except OSError as err:
        message = f"cannot end the maintenance in {work}: {err.strerror}"
        raise BackupError(message) from err


def run(target: BackupTarget, *, now: datetime, job: Job, keep: int = KEEP) -> Path:
    """Back up, then delete what is beyond the last `keep`.

    Raises:
        MaintenanceError: the database is being replaced.
        BackupError: nothing was stored, for any other reason.
    """
    with exclusive(job.work):
        # Under the lock: whoever begins a maintenance waits for this lock after leaving the mark.
        if in_maintenance(job.work):
            message = "a restore is going on (maintenance), no backup is made until it is over"
            raise MaintenanceError(message)
        stored = create_backup(target, now=now, job=job)
        try:
            for name in expired(target.list(), keep=keep):
                target.delete(name)
        except BackupError as err:
            # The new backup is good and a deploy may wait for it: old files must not stop that.
            sys.stderr.write(f"hub-backup: old backups were not deleted: {err}\n")
    return stored


# --- age of the newest backup ----------------------------------------------------------------


def staleness(names: Iterable[str], *, now: datetime) -> str | None:
    """What is wrong with the newest backup's age, or nothing."""
    name = newest(names)
    made = taken_at(name) if name else None
    if made is None:
        return "there is no backup at all"
    age = now - made
    if age <= MAX_AGE:
        return None
    return f"the newest backup ({name}) is {age // timedelta(hours=1)} hours old"


def send_telegram(text: str, *, token_file: Path, chat_id_file: Path) -> None:
    """Send through the alert bot (ADR-018), which only sends and never polls."""
    try:
        token = token_file.read_text(encoding="utf-8").strip()
        chat_id = chat_id_file.read_text(encoding="utf-8").strip()
    except OSError as err:
        message = f"cannot read {err.filename}: {err.strerror}"
        raise BackupError(message) from err
    # WATCH: token nằm trong URL, và lỗi "invalid URL" của urllib in cả URL ra log. Kiểm trước.
    if not BOT_TOKEN.fullmatch(token):
        message = f"{token_file} does not hold a bot token"
        raise BackupError(message)
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    try:
        with urllib.request.urlopen(
            f"{TELEGRAM_API}/bot{token}/sendMessage", data=body, timeout=TELEGRAM_TIMEOUT_SECONDS
        ):
            pass
    except urllib.error.HTTPError as err:
        message = f"Telegram answered {err.code}"
        raise BackupError(message) from err
    # LEARN: trả lời không phải HTTP (proxy hỏng) là HTTPException, không phải OSError.
    except (OSError, http.client.HTTPException) as err:
        message = f"cannot reach Telegram: {err}"
        raise BackupError(message) from err


# --- command line ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class Config:
    """`/etc/hub/backup.toml`. Every key is optional."""

    project: str = "personal-hub-staging"  # the Compose project
    target: str = "/var/lib/hub/backups"  # a directory, or `rclone:<remote>:<bucket>/<folder>`
    recipients_file: str = "/etc/hub/backup-recipients.txt"
    work_dir: str = "/var/lib/hub/backup-work"
    keep: int = KEEP
    rclone_config: str = "/etc/hub/rclone.conf"
    bot_token_file: str = "/etc/hub/alert_bot_token"
    chat_id_file: str = "/etc/hub/alert_chat_id"

    def open_target(self) -> BackupTarget:
        kind, separator, remote = self.target.partition(":")
        if separator and kind == "rclone":
            return RcloneTarget(remote=remote, config=Path(self.rclone_config))
        return DirectoryTarget(Path(self.target))

    def job(self, kind: str) -> Job:
        source = DockerSource(
            container=f"{self.project}-postgres-1", volume=f"{self.project}_learning_files"
        )
        return Job(
            source=source,
            recipients=Path(self.recipients_file),
            work=Path(self.work_dir),
            kind=kind,
        )


def load_config(path: Path | None) -> Config:
    """Read the config. The default file may be absent, one that was asked for may not."""
    if path is None and not DEFAULT_CONFIG.exists():
        return Config()
    path = path or DEFAULT_CONFIG
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        message = f"cannot read {path}: {err}"
        raise BackupError(message) from err
    defaults = {item.name: item.default for item in fields(Config)}
    wrong = [
        name
        for name, value in values.items()
        if name not in defaults or type(value) is not type(defaults[name])
    ]
    config = Config(**values) if not wrong else Config()
    if wrong or config.keep < 1:
        message = f"{path}: wrong setting: {', '.join(wrong) or 'keep'}"
        raise BackupError(message)
    return config


def _parse(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="hub-backup", description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--config", type=Path, help=f"default: {DEFAULT_CONFIG}")
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("run", help="make a backup, then delete the oldest")
    make.add_argument("--kind", choices=KINDS, default="daily")
    commands.add_parser("check-age", help="send an alert when the newest backup is too old")
    check = commands.add_parser("verify", help="check the checksums of one backup file")
    check.add_argument("path", type=Path)
    return parser.parse_args(argv)


def _check_age(config: Config) -> None:
    try:
        problem = staleness(config.open_target().list(), now=datetime.now(UTC))
    except BackupError as err:
        problem = f"the backups cannot be listed: {err}"
    if problem is None:
        return
    send_telegram(
        f"⚠️ {config.project}: {problem}",
        token_file=Path(config.bot_token_file),
        chat_id_file=Path(config.chat_id_file),
    )
    raise BackupError(problem)


def _execute(options: argparse.Namespace) -> None:
    if options.command == "verify":
        report = verify(options.path)
        if not report.ok:
            raise BackupError("; ".join(report.problems))
        sys.stdout.write(f"{report.name}: checksums match\n")
        return
    config = load_config(options.config)
    if options.command == "check-age":
        _check_age(config)
        return
    job = config.job(options.kind)
    try:
        stored = run(config.open_target(), now=datetime.now(UTC), job=job, keep=config.keep)
    except MaintenanceError as err:
        if options.kind != "daily":  # a deploy must not go on without its backup
            raise
        # Not a failure of the timer: `check-age` speaks up when the maintenance lasts too long.
        sys.stderr.write(f"hub-backup: {err}\n")
        return
    sys.stdout.write(f"{stored}\n")


def main(argv: Sequence[str]) -> int:
    """Exit 0 when it worked, 1 when it did not, 2 for a wrong command line."""
    options = _parse(argv)
    os.umask(0o077)
    # `systemctl stop` must unwind the `with` blocks, or a half backup stays on the disk.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(TERMINATED))
    try:
        _execute(options)
    except BackupError as err:
        sys.stderr.write(f"hub-backup: {err}\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
