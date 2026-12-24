"""`make restore-drill`: restore a backup into a throwaway Postgres and compare every row and file.

A backup nobody has restored is only a hope. The drill needs your private age key, touches no
running environment, and reports how long the restore took (goal: under two hours, spec §12.2).
"""

import argparse
import hashlib
import json
import secrets
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Final

from hub_backup import CONTENTS, DATABASES, DOCUMENTS, MEMBERS, newest, verify
from hub_tools.age_key import build_image
from hub_tools.environment import (
    RestoreError,
    Server,
    StoredDocument,
    output_of,
    run_step,
)
from hub_tools.sops import SecretsError, container_user, identity_path
from hub_tools.testing.postgres import (
    DATABASE_NAME,
    INIT_SCRIPT,
    PASSWORDS,
    SCRIPT,
    TEMPORAL_PASSWORD,
    compose_image,
)

BACKUPS: Final = Path("~/personal-hub-backups")
CONTAINER_PREFIX: Final = "hub-restore-drill-"
GOAL_SECONDS: Final = 2 * 3600
STARTUP_TIMEOUT_SECONDS: Final = 90
POLL_SECONDS: Final = 0.5
READ_BYTES: Final = 1024 * 1024

type Rows = Mapping[str, Mapping[str, int]]


@dataclass(frozen=True, slots=True, kw_only=True)
class Outcome:
    problems: tuple[str, ...]
    rows: int = 0
    documents: int = 0
    seconds: float = 0


def newest_backup(directory: Path) -> Path:
    names = [path.name for path in directory.iterdir()] if directory.is_dir() else []
    name = newest(names)
    if name is None:
        message = f"no backup in {directory}; run `make backup-pull host=<server>` first"
        raise RestoreError(message)
    return directory / name


# --- reading a backup ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True, kw_only=True)
class OpenBackup:
    """A backup taken apart. The parts on the disk are still encrypted."""

    directory: Path
    identity: Path
    age_image: str

    @contextmanager
    def read(self, member: str) -> Iterator[IO[bytes]]:
        """The clear bytes of one part, as a stream that never touches the disk."""
        options = ["--rm", "-i", "--network", "none", "--user", container_user()]
        mount = ["--volume", f"{self.identity}:/keys.txt:ro", "--entrypoint", "/age"]
        decrypt = [self.age_image, "--decrypt", "--identity", "/keys.txt"]
        with (
            (self.directory / member).open("rb") as sealed,
            output_of(["docker", "run", *options, *mount, *decrypt], stdin=sealed) as clear,
        ):
            yield clear

    def rows(self) -> dict[str, dict[str, int]]:
        with self.read(CONTENTS) as clear:
            rows: dict[str, dict[str, int]] = json.loads(clear.read())["rows"]
        return rows


@contextmanager
def open_backup(archive: Path, *, identity: Path) -> Iterator[OpenBackup]:
    """Check the checksums and unpack.

    Raises:
        RestoreError: the backup is damaged, or there is no key to open it with.
    """
    report = verify(archive)
    if not report.ok:
        message = f"{archive.name}: {'; '.join(report.problems)}"
        raise RestoreError(message)
    if not identity.is_file():
        message = f"your private age key is not at {identity}"
        raise RestoreError(message)
    with tempfile.TemporaryDirectory(prefix="hub-restore-") as directory:
        with tarfile.open(archive, "r:") as tar:
            for member in MEMBERS:
                tar.extract(member, directory, filter="data")
        yield OpenBackup(directory=Path(directory), identity=identity, age_image=build_image())


# --- comparing -------------------------------------------------------------------------------


def compare_rows(expected: Rows, actual: Rows) -> list[str]:
    """Differences between what the backup counted and what a server holds."""
    problems = []
    for database, tables in expected.items():
        if not tables:
            problems.append(f"{database}: the backup holds no table at all")
        found = actual.get(database, {})
        for table in sorted(tables):
            if found.get(table) != tables[table]:
                have = found.get(table, "no")
                problems.append(
                    f"{database}: {table} has {have} rows, the backup counted {tables[table]}"
                )
    return problems


def compare_documents(expected: Mapping[str, StoredDocument], stream: IO[bytes]) -> list[str]:
    """Every document row needs its file, with the very bytes that were uploaded."""
    found = {}
    # LEARN: "r|" đọc tar như một dòng chảy, không seek, nên file rõ không cần nằm trên đĩa.
    with tarfile.open(fileobj=stream, mode="r|") as tar:
        for member in tar:
            content = tar.extractfile(member)
            if content is not None:
                key = member.name.removeprefix("./")
                found[key] = StoredDocument(size=member.size, sha256=_sha256(content))
    problems = []
    for key, document in sorted(expected.items()):
        if key not in found:
            problems.append(f"document {key}: the file is missing")
        elif found[key] != document:
            problems.append(f"document {key}: the file is not the one that was uploaded")
    return problems


def _sha256(stream: IO[bytes]) -> str:
    digest = hashlib.sha256()
    while block := stream.read(READ_BYTES):
        digest.update(block)
    return digest.hexdigest()


# --- the drill -------------------------------------------------------------------------------


@contextmanager
def throwaway_server() -> Iterator[Server]:
    """An empty Postgres of the version in Compose, with the roles a dump needs.

    It holds real data for a few minutes, so it has no network and no published port.
    """
    name = f"{CONTAINER_PREFIX}{secrets.token_hex(4)}"
    variables = {
        "POSTGRES_PASSWORD": secrets.token_hex(16),
        "POSTGRES_DB": DATABASE_NAME,
        "POSTGRES_USER": "postgres",
        "HUB_DB_SERVICES": " ".join(PASSWORDS),
        "HUB_DB_PASSWORD_TEMPORAL": TEMPORAL_PASSWORD,
        **{f"HUB_DB_PASSWORD_{service.upper()}": service for service in PASSWORDS},
    }
    options = ["--detach", "--name", name, "--network", "none"]
    settings = [part for key, value in variables.items() for part in ("--env", f"{key}={value}")]
    mount = ["--volume", f"{SCRIPT}:{INIT_SCRIPT}:ro"]
    try:
        run_step(["docker", "run", *options, *settings, *mount, compose_image()])
        _wait_until_ready(name)
        yield Server(docker=("docker",), container=name)
    finally:
        # --volumes: the anonymous volume holds the clear data.
        run_step(["docker", "rm", "--force", "--volumes", name])


def _wait_until_ready(container: str) -> None:
    # As in Compose: -h, because during the init Postgres listens on the socket only.
    ready = ["docker", "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while subprocess.run(ready, check=False, capture_output=True, timeout=30).returncode != 0:
        if time.monotonic() > deadline:
            message = f"the throwaway Postgres did not start in {STARTUP_TIMEOUT_SECONDS} s"
            raise RestoreError(message)
        time.sleep(POLL_SECONDS)


def restore_databases(backup: OpenBackup, server: Server) -> list[str]:
    """Replace the databases of `server` and compare the rows."""
    for database in DATABASES:
        with backup.read(f"{database}.dump.age") as dump:
            server.restore(dump)
    actual = {database: server.row_counts(database) for database in DATABASES}
    return compare_rows(backup.rows(), actual)


def drill(archive: Path, *, identity: Path) -> Outcome:
    """Restore everything once and compare. A damaged backup is an outcome, not an exception."""
    started = time.monotonic()
    try:
        with open_backup(archive, identity=identity) as backup, throwaway_server() as server:
            problems = restore_databases(backup, server)
            documents = server.documents()
            with backup.read(DOCUMENTS) as tar:
                problems += compare_documents(documents, tar)
            rows = sum(sum(tables.values()) for tables in backup.rows().values())
    except (RestoreError, SecretsError, tarfile.TarError) as err:
        return Outcome(problems=(str(err),), seconds=time.monotonic() - started)
    return Outcome(
        problems=tuple(problems),
        rows=rows,
        documents=len(documents),
        seconds=time.monotonic() - started,
    )


def main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="restore-drill", description=__doc__)
    parser.add_argument("--backup", type=Path, help=f"default: the newest in {BACKUPS}")
    options = parser.parse_args(argv)
    try:
        archive = options.backup or newest_backup(BACKUPS.expanduser())
    except RestoreError as err:
        sys.stderr.write(f"restore-drill: {err}\n")
        return 1
    outcome = drill(archive, identity=identity_path())
    if outcome.problems:
        details = "\n".join(f"  {problem}" for problem in outcome.problems)
        sys.stderr.write(f"restore-drill: {archive.name} FAILED\n{details}\n")
        return 1
    sys.stdout.write(
        f"{archive.name}: {outcome.rows} rows and {outcome.documents} documents restored "
        f"and compared in {outcome.seconds:.0f} s\n"
    )
    if outcome.seconds > GOAL_SECONDS:
        sys.stderr.write("restore-drill: slower than the goal of two hours\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
