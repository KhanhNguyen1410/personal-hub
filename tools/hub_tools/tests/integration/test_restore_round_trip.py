"""Back up a real Postgres with real `age` and throwaway keys, then restore it for real."""

import hashlib
import io
import json
import os
import subprocess
import tarfile
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

import pytest
from testcontainers.core.container import DockerContainer

import hub_backup
from hub_backup import (
    RESTORE_MARK,
    BackupError,
    DirectoryTarget,
    DockerSource,
    Job,
    RcloneTarget,
    create_backup,
)
from hub_tools import orphan_files, restore, restore_drill
from hub_tools.age_key import build_image, create_key
from hub_tools.environment import Environment, RestoreError, environment, run_step
from hub_tools.restore_drill import drill
from hub_tools.testing.postgres import postgres_container, wait_until_provisioned
from hub_tools.testing.service_db import migrated_service_database

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
NOW: Final = datetime(2026, 12, 24, 2, 15, tzinfo=UTC)
# The Python of the server (Ubuntu 24.04), and the rclone the backups were tried with.
SERVER_PYTHON: Final = (
    "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)
RCLONE: Final = (
    "rclone/rclone:1.76.1@sha256:62dae32d3bf7a5d665b6bdb184ae8a154f94a4ef3481de0172d9f25768166134"
)
FILES: Final = {uuid.UUID(int=1): b"first document", uuid.UUID(int=2): os.urandom(300_000)}
TICKS: Final = """\
CREATE TABLE IF NOT EXISTS public.ticks (n int);
DO $$ BEGIN FOR n IN 1..1000000 LOOP INSERT INTO public.ticks VALUES (n); COMMIT; END LOOP; END $$;
"""
STOP_TICKS: Final = """\
SELECT pg_terminate_backend(pid) FROM pg_stat_activity
WHERE query LIKE '%public.ticks%' AND pid <> pg_backend_pid()
"""


def program_from_image(image: str, inside: str, directory: Path) -> None:
    """Take a static binary out of an image, to run it as the server does: from PATH."""
    container = run_step(["docker", "create", image]).strip()
    try:
        run_step(["docker", "cp", f"{container}:{inside}", str(directory)])
    finally:
        run_step(["docker", "rm", container])


@pytest.fixture(scope="module")
def programs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("bin")
    program_from_image(build_image(), "/age", directory)
    return directory


def start_environment(name: str) -> tuple[Environment, DockerContainer]:
    """A Postgres and a documents volume, named and labelled as Compose does it."""
    target = environment(name)
    labels = {
        "com.docker.compose.project": target.project,
        "com.docker.compose.service": "postgres",
    }
    container = postgres_container().with_name(target.server.container).with_kwargs(labels=labels)
    container.start()
    run_step(["docker", "volume", "create", target.volume])
    wait_until_provisioned(container)
    return target, container


def stop_environment(target: Environment) -> None:
    run_step(["docker", "rm", "--force", "--volumes", target.server.container])
    run_step(["docker", "volume", "rm", "--force", target.volume])


@pytest.fixture(scope="module")
def source() -> Iterator[Environment]:
    """An environment with migrated services, two documents and data of Temporal."""
    name = f"t7-source-{uuid.uuid4().hex[:8]}"
    try:
        target, container = start_environment(name)
        for service in ("core", "learning", "trading", "ops"):
            migrations = ROOT / "services" / service / "migrations"
            migrated_service_database(service, container, migrations)
        for file_id, data in FILES.items():
            digest = hashlib.sha256(data).hexdigest()
            target.server.query(
                "hub",
                "INSERT INTO learning.documents VALUES "
                f"('{file_id}', 'a.pdf', 'application/pdf', {len(data)}, '{digest}', now())",
            )
        put_files(target, {file_id.hex: data for file_id, data in FILES.items()})
        for database in ("temporal", "temporal_visibility"):
            target.server.query(
                database, "CREATE TABLE executions AS SELECT generate_series(1, 5000) AS shard_id"
            )
        yield target
    finally:
        stop_environment(environment(name))


def put_files(target: Environment, files: dict[str, bytes]) -> None:
    """Write into the volume as the `learning` container does: uid 10001."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(f"./{name}")
            info.size, info.uid, info.gid, info.mode = len(data), 10001, 10001, 0o600
            tar.addfile(info, io.BytesIO(data))
    path = Path(os.environ["PYTEST_TAR_DIRECTORY"]) / f"{uuid.uuid4().hex}.tar"
    path.write_bytes(buffer.getvalue())
    with path.open("rb") as tar_file:
        target.write_documents(tar_file)


@pytest.fixture(scope="module", autouse=True)
def _scratch(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PYTEST_TAR_DIRECTORY", str(tmp_path_factory.mktemp("tar")))
        yield


type MakeBackup = Callable[[Environment], Path]


@pytest.fixture
def identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A throwaway private key, where the tools look for the real one."""
    path = tmp_path / "keys" / "me.txt"
    (tmp_path / "recipients.txt").write_text(create_key(path) + "\n", encoding="utf-8")
    monkeypatch.setenv("SOPS_AGE_KEY_FILE", str(path))
    return path


@pytest.fixture
def make_backup(
    tmp_path: Path, identity: Path, programs: Path, monkeypatch: pytest.MonkeyPatch
) -> MakeBackup:
    assert identity.is_file()
    monkeypatch.setenv("PATH", str(programs), prepend=":")
    for name in ("work", "store"):
        (tmp_path / name).mkdir()

    def make(target: Environment) -> Path:
        docker = DockerSource(container=target.server.container, volume=target.volume)
        job = Job(source=docker, recipients=tmp_path / "recipients.txt", work=tmp_path / "work")
        return create_backup(DirectoryTarget(tmp_path / "store"), now=NOW, job=job)

    return make


def test_a_backup_taken_during_writes_restores_every_row_and_file(
    source: Environment, make_backup: MakeBackup, identity: Path
) -> None:
    # Rows keep arriving while the dump runs: the counts must come from the same snapshot.
    writer = ["docker", "exec", source.server.container, "psql", "-U", "postgres", "-d", "hub"]
    with subprocess.Popen([*writer, "-c", TICKS.split("\n")[0], "-c", TICKS.split("\n")[1]]) as run:
        while run.poll() is None and not _ticks(source):
            pass
        archive = make_backup(source)
        still_writing = run.poll() is None
        source.server.query("hub", STOP_TICKS)
        run.wait()

    outcome = drill(archive, identity=identity)

    assert still_writing, "the writer finished before the dump: the test proves nothing"
    assert outcome.problems == ()
    assert outcome.documents == len(FILES)
    assert outcome.rows > 2 * 5000
    leftovers = run_step(
        ["docker", "ps", "-aq", "--filter", f"name={restore_drill.CONTAINER_PREFIX}"]
    )
    assert leftovers == ""


def _ticks(source: Environment) -> int:
    try:
        return int(source.server.query("hub", "SELECT count(*) FROM public.ticks"))
    except RestoreError:  # the table is not there yet
        return 0


def test_corrupt_backup_fails_the_drill(
    source: Environment, make_backup: MakeBackup, identity: Path
) -> None:
    archive = make_backup(source)
    data = bytearray(archive.read_bytes())
    data[len(data) // 2] ^= 1
    archive.write_bytes(data)

    outcome = drill(archive, identity=identity)

    assert "does not match its checksum" in "".join(outcome.problems)


def test_a_dump_changed_together_with_its_checksum_fails_the_drill(
    source: Environment, make_backup: MakeBackup, identity: Path
) -> None:
    archive = make_backup(source)
    with tarfile.open(archive) as tar:
        parts = {item.name: tar.extractfile(item).read() for item in tar}  # type: ignore[union-attr]
    changed = bytearray(parts["temporal.dump.age"])
    changed[-1] ^= 1
    parts["temporal.dump.age"] = bytes(changed)
    manifest: dict[str, Any] = json.loads(parts["manifest.json"])
    manifest["members"]["temporal.dump.age"]["sha256"] = hashlib.sha256(changed).hexdigest()
    parts["manifest.json"] = json.dumps(manifest).encode()
    with tarfile.open(archive, "w") as tar:
        for name, content in parts.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
    assert hub_backup.verify(archive).ok

    outcome = drill(archive, identity=identity)

    assert outcome.problems


def test_missing_document_fails_the_drill(
    source: Environment, make_backup: MakeBackup, identity: Path
) -> None:
    key, data = uuid.UUID(int=1).hex, FILES[uuid.UUID(int=1)]
    source.delete_files([key])
    try:
        archive = make_backup(source)
    finally:
        put_files(source, {key: data})

    outcome = drill(archive, identity=identity)

    assert outcome.problems == (f"document {key}: the file is missing",)


def test_the_wrong_private_key_fails_the_drill(
    source: Environment, make_backup: MakeBackup, tmp_path: Path
) -> None:
    archive, other = make_backup(source), tmp_path / "keys" / "other.txt"
    create_key(other)

    outcome = drill(archive, identity=other)

    assert "no identity matched" in "".join(outcome.problems)


def test_restore_replaces_another_environment(
    source: Environment,
    make_backup: MakeBackup,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    archive, name = make_backup(source), f"t7-target-{uuid.uuid4().hex[:8]}"
    later = "f" * 32
    monkeypatch.setattr("builtins.input", lambda _prompt: name)
    try:
        target, _ = start_environment(name)
        target.server.query("hub", "CREATE TABLE public.newer_than_the_backup (n int)")
        put_files(target, {later: b"uploaded after the backup"})

        code = restore.main(["--env", name, "--backup", str(archive)])

        assert code == 0, capsys.readouterr().err
        assert target.server.documents() == source.server.documents()
        assert target.server.row_counts("hub") == source.server.row_counts("hub")
        # The service role still works, and nobody else may connect.
        assert _as_role(target, "learning_svc", "SELECT count(*) FROM documents") == "2"
        with pytest.raises(RestoreError, match="permission denied"):
            _as_role(target, "temporal", "SELECT 1")
        # A tar from 1970: old enough to be judged.
        assert orphan_files.main(["--env", name]) == 0
        assert later in capsys.readouterr().out
        assert orphan_files.main(["--env", name, "--delete"]) == 0
        assert set(target.files()) == {file_id.hex for file_id in FILES}
    finally:
        stop_environment(environment(name))


def test_a_restore_that_was_cut_off_leaves_its_mark_until_one_succeeds(
    source: Environment, make_backup: MakeBackup, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive, name = make_backup(source), f"t7-cut-{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr("builtins.input", lambda _prompt: name)
    marked = f"SELECT EXISTS (SELECT FROM pg_database WHERE datname = '{RESTORE_MARK}')"

    def cut_off(*_args: object) -> list[str]:
        message = "the connection is gone"
        raise RestoreError(message)

    try:
        target, _ = start_environment(name)
        with monkeypatch.context() as patch:
            patch.setattr(restore, "restore_databases", cut_off)
            assert restore.main(["--env", name, "--backup", str(archive)]) == 1
            assert restore.main(["--env", name, "--backup", str(archive)]) == 1
        assert target.server.query("postgres", marked) == "t"

        assert restore.main(["--env", name, "--backup", str(archive)]) == 0
        assert target.server.query("postgres", marked) == "f"
    finally:
        stop_environment(environment(name))


def _as_role(target: Environment, role: str, sql: str) -> str:
    psql = ["psql", "-XAtq", "-U", role, "-d", "hub", "-c", sql]
    return run_step(["docker", "exec", target.server.container, *psql]).strip()


def test_a_real_rclone_stores_lists_and_deletes(
    programs: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Against a folder: the S3 backend itself is not covered here."""
    program_from_image(RCLONE, "/usr/local/bin/rclone", programs)
    monkeypatch.setenv("PATH", str(programs), prepend=":")
    (tmp_path / "remote").mkdir()
    (tmp_path / "rclone.conf").touch()
    archive = tmp_path / "hub-20261224T021500Z-daily.tar"
    archive.write_bytes(b"x" * 1000)
    target = RcloneTarget(remote=f":local:{tmp_path}/remote", config=tmp_path / "rclone.conf")

    target.put(archive)

    assert target.list() == [archive.name]
    assert (tmp_path / "remote" / archive.name).read_bytes() == archive.read_bytes()
    target.delete(archive.name)
    assert target.list() == []
    with pytest.raises(BackupError, match="rclone failed"):
        target.delete(archive.name)


# --- on the Python of the server --------------------------------------------------------------

FAKE_DOCKER: Final = """\
#!/bin/sh
case "$*" in
  *psql*) cat > /dev/null & echo 0-1; echo '{"public.t": 1}'; wait ;;
  *pg_dump* | run*) head -c "$FAKE_BYTES" /dev/urandom ;;
  *) echo sha256:fake ;;
esac
"""


def _on_the_server(directory: Path, programs: Path, fake_bytes: int) -> Any:
    """Run the script in a container whose whole /var/lib/hub is a 4 MiB disk."""
    (directory / "docker").write_text(FAKE_DOCKER, encoding="utf-8")
    (directory / "docker").chmod(0o755)
    show = 'python3 -I /hub_backup.py run; code=$?; ls -A /var/lib/hub/*; exit "$code"'
    return subprocess.run(
        [
            *("docker", "run", "--rm", "--network", "none", "--env", f"FAKE_BYTES={fake_bytes}"),
            *("--tmpfs", "/var/lib/hub:size=4m"),
            *("-v", f"{ROOT}/deploy/host/hub_backup.py:/hub_backup.py:ro"),
            *("-v", f"{directory}/docker:/usr/local/bin/docker:ro"),
            *("-v", f"{programs}/age:/usr/local/bin/age:ro"),
            *("-v", f"{directory}/recipients.txt:/etc/hub/backup-recipients.txt:ro"),
            *(SERVER_PYTHON, "sh", "-c", f"mkdir /var/lib/hub/backups; {show}"),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=300,
    )


@pytest.mark.usefixtures("identity")
def test_the_script_runs_on_the_python_of_the_server(tmp_path: Path, programs: Path) -> None:
    result = _on_the_server(tmp_path, programs, fake_bytes=1000)

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("/var/lib/hub/backups/hub-")


@pytest.mark.usefixtures("identity")
def test_a_really_full_disk_leaves_nothing_behind(tmp_path: Path, programs: Path) -> None:
    result = _on_the_server(tmp_path, programs, fake_bytes=1_500_000)

    assert result.returncode == 1
    assert "no space left on device" in result.stderr.lower()
    assert "hub-2" not in result.stdout
    assert "backup-" not in result.stdout.replace("/var/lib/hub/backup-work:", "")
