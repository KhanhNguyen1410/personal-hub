"""One Hub environment as the restore tools see it: its Postgres container and documents volume.

Everything goes through the `docker` command, so the same code works on a throwaway container, on
the stack of this machine and, with `docker --host ssh://...`, on the server.
"""

import json
import re
import subprocess
import tarfile
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from typing import IO, Final

from hub_backup import ROW_COUNTS_SQL

STEP_TIMEOUT_SECONDS: Final = 3600
EXIT_SECONDS: Final = 5
# An upload writes the file first and its row afterwards: a young file may still get its row.
SETTLED_MINUTES: Final = 60
ENVIRONMENT: Final = re.compile(r"[a-z][a-z0-9-]*")
DOCUMENTS_SQL: Final = """\
SELECT coalesce(json_object_agg(replace(id::text, '-', ''), json_build_array(size_bytes, sha256)),
                '{}')
FROM learning.documents;
"""


class RestoreError(Exception):
    """A restore, or the check of one, cannot go on."""


@dataclass(frozen=True, slots=True, kw_only=True)
class StoredDocument:
    """What the database says about one uploaded file."""

    size: int
    sha256: str


def run_step(
    args: Sequence[str], *, stdin: IO[bytes] | None = None, stdout: IO[bytes] | None = None
) -> str:
    """Run a command to its end and return its output, unless that goes to `stdout`.

    Raises:
        RestoreError: with what the command wrote to its error output.
    """
    try:
        result = subprocess.run(
            args,
            stdin=stdin or subprocess.DEVNULL,
            stdout=stdout or subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
            timeout=STEP_TIMEOUT_SECONDS,
        )
    except FileNotFoundError as err:
        message = f"{args[0]} is not installed"
        raise RestoreError(message) from err
    except subprocess.TimeoutExpired as err:
        message = f"{args[0]} took longer than {STEP_TIMEOUT_SECONDS} s"
        raise RestoreError(message) from err
    except subprocess.CalledProcessError as err:
        message = f"{args[0]} failed: {err.stderr.decode(errors='replace').strip()}"
        raise RestoreError(message) from err
    return (result.stdout or b"").decode()


@contextmanager
def output_of(args: Sequence[str], *, stdin: IO[bytes] | None = None) -> Iterator[IO[bytes]]:
    """The output of a command as a stream. Leaving the block checks that the command succeeded."""
    with subprocess.Popen(
        args,
        stdin=stdin or subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        assert process.stdout is not None
        try:
            yield process.stdout
            # WATCH: tar dừng đọc ở dấu hết file, trước khi lệnh kia ghi xong. Đóng ống lúc đó thì
            # lệnh kia chết vì broken pipe và một lần chạy tốt bị báo là hỏng.
            while process.stdout.read(1024 * 1024):
                pass
        except (RestoreError, tarfile.TarError, ValueError) as err:
            # The reader choked on a stream that was cut short: the reason is with the writer.
            with suppress(subprocess.TimeoutExpired):
                _require_success(process, timeout=EXIT_SECONDS, cause=err)
            raise
        else:
            _require_success(process, timeout=STEP_TIMEOUT_SECONDS)
        finally:
            process.kill()


def _require_success(
    process: subprocess.Popen[bytes], *, timeout: float, cause: Exception | None = None
) -> None:
    code = process.wait(timeout=timeout)
    if code != 0 and process.stderr is not None:
        problem = process.stderr.read().decode(errors="replace").strip()
        message = f"docker failed: {problem or cause}"
        raise RestoreError(message) from cause


@dataclass(frozen=True, slots=True, kw_only=True)
class Server:
    """A Postgres container where the superuser logs in over the local socket."""

    docker: tuple[str, ...]
    container: str

    def query(self, database: str, sql: str) -> str:
        psql = ["psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-d", database]
        return run_step([*self.docker, "exec", self.container, *psql, "-c", sql]).strip()

    def row_counts(self, database: str) -> dict[str, int]:
        counts: dict[str, int] = json.loads(self.query(database, ROW_COUNTS_SQL))
        return counts

    def documents(self) -> dict[str, StoredDocument]:
        """The uploaded files that must exist, by storage key (`id.hex`, ADR-008)."""
        rows = json.loads(self.query("hub", DOCUMENTS_SQL))
        return {
            key: StoredDocument(size=size, sha256=digest) for key, (size, digest) in rows.items()
        }

    def restore(self, dump: IO[bytes]) -> None:
        """Drop the database the dump holds and create it again from the dump."""
        # LEARN: --create lấy cả tên, chủ và quyền CONNECT của database từ dump; role thì không có
        # trong pg_dump, chúng phải được provision-db.sh tạo trước.
        options = ["--clean", "--if-exists", "--create", "--exit-on-error"]
        command = ["pg_restore", "--username=postgres", "--dbname=postgres", *options]
        run_step([*self.docker, "exec", "-i", self.container, *command], stdin=dump)


@dataclass(frozen=True, slots=True, kw_only=True)
class Environment:
    """A Compose project with a `postgres` service and a `learning_files` volume."""

    docker: tuple[str, ...]
    project: str

    @property
    def server(self) -> Server:
        return Server(docker=self.docker, container=f"{self.project}-postgres-1")

    @property
    def volume(self) -> str:
        return f"{self.project}_learning_files"

    def running_services(self) -> set[str]:
        label = f"label=com.docker.compose.project={self.project}"
        service = '{{.Label "com.docker.compose.service"}}'
        output = run_step([*self.docker, "ps", "--filter", label, "--format", service])
        return set(output.split())

    def require_ready(self) -> None:
        """Only Postgres may run: a service that writes during a restore mixes old and new data."""
        running = self.running_services()
        if "postgres" not in running:
            message = f"{self.project}: postgres is not running"
            raise RestoreError(message)
        if others := sorted(running - {"postgres"}):
            message = f"{self.project}: stop these first: {', '.join(others)}"
            raise RestoreError(message)
        # `docker run -v` would silently create a volume that does not exist.
        run_step([*self.docker, "volume", "inspect", self.volume])

    def _on_volume(self, *command: str, stdin: bool = False) -> list[str]:
        """A throwaway container on the documents volume, from an image that is there already."""
        inspect = [*self.docker, "inspect", "--format", "{{.Image}}", self.server.container]
        image = run_step(inspect).strip()
        options = ["--rm", "--pull", "never", "--network", "none", *(["-i"] if stdin else [])]
        mount = ["--volume", f"{self.volume}:/documents", "--workdir", "/documents"]
        program, *arguments = command
        entry = ["--entrypoint", program, image, *arguments]
        return [*self.docker, "run", *options, *mount, *entry]

    def read_documents(self) -> list[str]:
        """The command that writes a tar of the volume."""
        return self._on_volume("tar", "-cf", "-", ".")

    def write_documents(self, tar: IO[bytes]) -> None:
        """Unpack over what is there. Files without a row stay and show up as orphans."""
        run_step(self._on_volume("tar", "-xf", "-", stdin=True), stdin=tar)

    def files(self) -> list[str]:
        """The files that are old enough to have their row."""
        find = ["find", ".", "-maxdepth", "1", "-type", "f", "-mmin", f"+{SETTLED_MINUTES}"]
        output = run_step(self._on_volume(*find))
        return [line.removeprefix("./") for line in output.splitlines()]

    def delete_files(self, names: Sequence[str]) -> None:
        for start in range(0, len(names), 500):  # far below the limit of one command line
            run_step(self._on_volume("rm", "-f", "--", *names[start : start + 500]))


def environment(name: str, *, host: str = "") -> Environment:
    """`dev`, `staging`...; `host` is a Docker address such as `ssh://user@server`."""
    if not ENVIRONMENT.fullmatch(name):
        message = f"not the name of an environment: {name!r}"
        raise RestoreError(message)
    docker = ("docker", "--host", host) if host else ("docker",)
    return Environment(docker=docker, project=f"personal-hub-{name}")
