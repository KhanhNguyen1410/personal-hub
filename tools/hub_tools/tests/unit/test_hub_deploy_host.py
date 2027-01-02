"""The part of `hub_deploy` that touches the server, with fake `docker` and `sops` programs."""

import contextlib
import json
import os
import socket
import stat
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import asdict, replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Final

import pytest

import hub_backup
import hub_deploy
from hub_deploy import (
    Config,
    DeployError,
    DockerHost,
    Release,
    State,
    StateStore,
    env_line,
    load_config,
    main,
    parse_manifest,
)

COMMIT: Final = "0123456789abcdef0123456789abcdef01234567"
DIGEST: Final = "sha256:" + "a" * 64
PREFIX: Final = "registry.test/personal-hub"
CORE: Final = f"{PREFIX}-core@{DIGEST}"
# Built here so that no scanner takes them for real ones.
PASSWORD: Final = "-".join(["not", "a", "real", "pass$word"])
PEM: Final = "\n".join(["-----BEGIN " + "PRIVATE KEY-----", "fake", "-----END ...-----", ""])
SECRETS: Final = {
    "env": {"HUB_DB_PASSWORD_CORE": PASSWORD},
    "core_signing_keys": {"20261224T000000Z": PEM},
    "sops": None,
}
RULES: Final = {
    "health": [{"path": "/hub/", "status": 200}],
    "service_clients": [
        {"client_id": "w", "secret_env": "HUB_DB_PASSWORD_CORE", "scopes": ["a:b"]}
    ],
}
SERVICES: Final[dict[str, dict[str, Any]]] = {
    "postgres": {"image": f"postgres:1@{DIGEST}"},
    "core-migrate": {"image": CORE, "restart": "no", "labels": {"hub.deploy.step": "migrate"}},
    "core": {"image": CORE, "depends_on": {"postgres": {}, "core-migrate": {}}},
    "namespace": {"image": CORE, "restart": "no", "labels": {"hub.deploy.step": "setup"}},
    "worker": {"image": CORE, "depends_on": {"namespace": {}}},
}

type Install = Callable[[str, str], None]


def manifest(**changes: Any) -> str:
    return json.dumps({"version": 1, "commit": COMMIT, "images": {"core": CORE}} | changes)


# --- the manifest ----------------------------------------------------------------------------


def test_a_manifest_names_the_commit_and_the_images() -> None:
    release = parse_manifest(manifest(), digest=DIGEST, prefix=PREFIX)

    assert release == Release(commit=COMMIT, digest=DIGEST, images={"core": CORE})


@pytest.mark.parametrize(
    "text",
    [
        *("", "[]", "{}", manifest(version=2), manifest(version=True), manifest(surprise=1)),
        *(manifest(commit="main"), manifest(commit=f"{COMMIT}\n"), manifest(images={})),
        manifest(images={"core": f"{PREFIX}-core:latest"}),
        manifest(images={"core": f"{PREFIX}-web@{DIGEST}"}),
        manifest(images={"core": f"evil.test/personal-hub-core@{DIGEST}"}),
        manifest(images={"../core": f"{PREFIX}-../core@{DIGEST}"}),
        manifest(images={"core": 1}),
    ],
)
def test_a_manifest_that_is_not_exact_is_refused(text: str) -> None:
    with pytest.raises(DeployError, match="manifest"):
        parse_manifest(text, digest=DIGEST, prefix=PREFIX)


# --- env file --------------------------------------------------------------------------------


def test_values_are_single_quoted_so_that_compose_keeps_a_dollar_sign() -> None:
    assert env_line("HUB_X", "a$b${C}") == "HUB_X='a$b${C}'\n"
    assert env_line("HUB_X", "it's") == "HUB_X='it\\'s'\n"


@pytest.mark.parametrize(
    ("name", "value"),
    [("HUB_X", "ends with \\"), ("HUB_X", "a\\'b"), ("PATH", "/evil"), ("HUB_X\nHUB_Y", "x=1")],
)
def test_what_an_env_file_cannot_hold_is_refused_by_name_only(name: str, value: str) -> None:
    with pytest.raises(DeployError) as caught:
        env_line(name, value)

    assert value not in str(caught.value)


# --- the server ------------------------------------------------------------------------------


@pytest.fixture
def install(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Install:
    """Put a shell script on PATH under the name of a real program. It logs its arguments."""
    programs = tmp_path / "bin"
    programs.mkdir()
    monkeypatch.setenv("PATH", str(programs), prepend=":")

    def write(name: str, body: str) -> None:
        path = programs / name
        log = f'echo "{name} $*" >> "{tmp_path}/calls"'
        path.write_text(f"#!/bin/sh\n{log}\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    write("docker", "exit 0")
    return write


@pytest.fixture
def config(tmp_path: Path) -> Config:
    (tmp_path / "backup.toml").write_text('project = "t6"\n', encoding="utf-8")
    return Config(
        release=f"{PREFIX}-release:staging",
        origin="http://127.0.0.1:1",
        state_dir=str(tmp_path / "state"),
        run_dir=str(tmp_path / "run"),
        age_key_file=str(tmp_path / "age.key"),
        backup_config=str(tmp_path / "backup.toml"),
        key_owner=os.getuid(),
        health_timeout=1,
        settle_seconds=0,
    )


@pytest.fixture
def host(config: Config) -> DockerHost:
    return DockerHost.from_config(config)


@pytest.fixture
def release(host: DockerHost, tmp_path: Path) -> Release:
    """A release whose files are on the disk already."""
    found = parse_manifest(manifest(), digest=DIGEST, prefix=PREFIX)
    files = host.files(found) / "deploy"
    (files / "compose").mkdir(parents=True)
    (files / "secrets").mkdir()
    (files.parent / "manifest.json").write_text(manifest(), encoding="utf-8")
    encrypted = "env:\n    HUB_DB_PASSWORD_CORE: ENC[AES256_GCM,data:x]\n"
    (files / "secrets" / "staging.enc.yaml").write_text(encrypted, encoding="utf-8")
    (files / "staging.json").write_text(json.dumps(RULES), encoding="utf-8")
    (tmp_path / "clear.json").write_text(json.dumps(SECRETS), encoding="utf-8")
    return found


@pytest.fixture
def sops(install: Install, tmp_path: Path) -> None:
    check = f'[ "$SOPS_AGE_KEY_FILE" = "{tmp_path}/age.key" ] || exit 9'
    install("sops", f'{check}\nexec cat "{tmp_path}/clear.json"')


def calls(tmp_path: Path) -> str:
    return (tmp_path / "calls").read_text(encoding="utf-8")


def readers_of(tmp_path: Path, table: str) -> set[str]:
    """The roles that have read the rows of `table`. Whether it exists is no row of it."""
    asked = [line for line in calls(tmp_path).splitlines() if f"FROM {table}" in line]
    return {line.partition(" -U ")[2].split()[0] for line in asked}


def compose_model(tmp_path: Path, install: Install, services: Mapping[str, Any]) -> None:
    (tmp_path / "model.json").write_text(json.dumps({"services": services}), encoding="utf-8")
    install("docker", f'case "$*" in *" config "*) cat "{tmp_path}/model.json";; esac')


@pytest.mark.usefixtures("sops")
def test_secrets_are_written_only_under_run(
    host: DockerHost, release: Release, tmp_path: Path
) -> None:
    host.decrypt(release)

    holding = {
        path.relative_to(tmp_path).parts[0]
        for path in tmp_path.rglob("*")
        if path.is_file()
        and any(text in path.read_text(encoding="utf-8") for text in (PASSWORD, "PRIVATE KEY"))
    }
    assert holding == {"run", "clear.json"}  # the second is what the fake sops prints


@pytest.mark.usefixtures("sops")
def test_the_signing_key_is_readable_by_core_only(host: DockerHost, release: Release) -> None:
    host.decrypt(release)

    key = host.memory(release) / "keys" / "20261224T000000Z.pem"
    assert key.read_text(encoding="utf-8") == PEM
    assert stat.S_IMODE(key.stat().st_mode) == 0o400
    assert stat.S_IMODE(key.parent.stat().st_mode) == 0o500
    assert stat.S_IMODE((host.memory(release) / "env").stat().st_mode) == 0o600
    assert stat.S_IMODE(host.memory(release).stat().st_mode) == 0o700


@pytest.mark.usefixtures("sops")
def test_the_env_file_names_images_and_key_folder(host: DockerHost, release: Release) -> None:
    host.decrypt(release)

    text = (host.memory(release) / "env").read_text(encoding="utf-8")
    assert f"HUB_IMAGE_CORE='{CORE}'\n" in text
    assert f"HUB_CORE_KEYS_HOST_DIR='{host.memory(release)}/keys'\n" in text
    assert f"HUB_DB_PASSWORD_CORE='{PASSWORD}'\n" in text


@pytest.mark.usefixtures("sops")
def test_mounted_keys_are_not_replaced_under_a_running_container(
    host: DockerHost, release: Release
) -> None:
    host.decrypt(release)
    before = (host.memory(release) / "keys").stat().st_ino

    host.decrypt(release)

    assert (host.memory(release) / "keys").stat().st_ino == before
    assert host.prepared(release.commit, release.digest)


@pytest.mark.usefixtures("sops")
def test_a_folder_docker_made_after_a_reboot_is_not_taken_for_the_secrets(
    host: DockerHost, release: Release, install: Install, tmp_path: Path
) -> None:
    """Docker starts the old containers first and creates the source of a bind mount it misses."""
    (host.memory(release) / "keys").mkdir(parents=True)
    assert not host.prepared(release.commit, release.digest)

    host.decrypt(release)

    assert (host.memory(release) / "keys" / "20261224T000000Z.pem").is_file()
    # `core` may still hold the empty folder, so it has to be made again.
    compose_model(tmp_path, install, SERVICES)
    host.start(release)
    assert " rm --stop --force core\n" in calls(tmp_path)


@pytest.mark.usefixtures("sops")
@pytest.mark.parametrize(
    "document",
    [
        [],
        {"env": {}, "core_signing_keys": {}},
        {"env": {"HUB_A": 1}, "core_signing_keys": {"k": PEM}},
        {"env": {"HUB_A": PASSWORD}, "core_signing_keys": {"../../k": PEM}},
        {"env": {"HUB_IMAGE_CORE": PASSWORD}, "core_signing_keys": {"k": PEM}},
        {"env": {"HUB_CORE_KEYS_HOST_DIR": PASSWORD}, "core_signing_keys": {"k": PEM}},
    ],
)
def test_secrets_of_an_unexpected_shape_are_refused(
    host: DockerHost, release: Release, tmp_path: Path, document: object
) -> None:
    (tmp_path / "clear.json").write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(DeployError) as caught:
        host.decrypt(release)

    assert PASSWORD not in str(caught.value)
    assert not host.prepared(release.commit, release.digest)


@pytest.mark.usefixtures("sops")
def test_a_secret_in_the_output_of_a_command_is_hidden(
    host: DockerHost, release: Release, install: Install
) -> None:
    host.decrypt(release)
    install("docker", f"echo 'cannot log in with {PASSWORD}' >&2; exit 1")

    with pytest.raises(DeployError, match=r"cannot log in with \*\*\*"):
        host.start(release)


@pytest.mark.usefixtures("sops")
def test_no_secret_is_an_argument_of_a_command(
    host: DockerHost, release: Release, install: Install, tmp_path: Path
) -> None:
    host.decrypt(release)
    compose_model(tmp_path, install, SERVICES)

    host.migrate(release)
    host.start(release)

    assert "create-client --client-id w --secret-env HUB_DB_PASSWORD_CORE" in calls(tmp_path)
    assert PASSWORD not in calls(tmp_path)


@pytest.mark.usefixtures("sops")
def test_only_migrate_runs_the_migration_jobs(
    host: DockerHost, release: Release, install: Install, tmp_path: Path
) -> None:
    host.decrypt(release)
    compose_model(tmp_path, install, SERVICES)

    host.start(release)
    assert "core-migrate" not in calls(tmp_path)
    host.migrate(release)

    assert " core-migrate\n" in calls(tmp_path)


@pytest.mark.usefixtures("sops")
def test_what_needs_a_setup_job_starts_after_it(
    host: DockerHost, release: Release, install: Install, tmp_path: Path
) -> None:
    host.decrypt(release)
    compose_model(tmp_path, install, SERVICES)

    host.start(release)

    lines = [line for line in calls(tmp_path).splitlines() if " up " in line or " run " in line]
    assert [line.rsplit(" ", 1)[1] for line in lines] == [
        *("postgres", "postgres", "namespace", "worker")
    ]
    assert lines[1].endswith(" core postgres")
    assert "create-client" in calls(tmp_path).split("namespace")[0]


@pytest.mark.usefixtures("sops")
def test_what_depends_on_somebody_else_is_started_last_and_not_waited_for(
    host: DockerHost, release: Release, install: Install, tmp_path: Path
) -> None:
    host.decrypt(release)
    prices = {"image": CORE, "labels": {"hub.deploy.optional": "true"}, "depends_on": {"core": {}}}
    compose_model(tmp_path, install, SERVICES | {"prices": prices})

    host.start(release)

    ups = [line for line in calls(tmp_path).splitlines() if " up " in line]
    assert [("prices" in line, "--wait" in line) for line in ups] == [
        *((False, True), (False, True), (False, True), (True, False))
    ]


@pytest.mark.usefixtures("sops")
def test_a_job_that_does_not_say_when_it_runs_is_refused(
    host: DockerHost, release: Release, install: Install, tmp_path: Path
) -> None:
    host.decrypt(release)
    unlabelled = SERVICES | {"surprise": {"image": CORE, "restart": "no"}}
    compose_model(tmp_path, install, unlabelled)

    with pytest.raises(DeployError, match=r"surprise.*hub\.deploy\.step"):
        host.migrate(release)

    assert " run " not in calls(tmp_path)


def test_an_image_without_a_digest_is_refused_before_anything_is_pulled(
    host: DockerHost, release: Release, install: Install, tmp_path: Path
) -> None:
    install("docker", 'case "$*" in *--images*) echo postgres:19.0-alpine;; esac')

    with pytest.raises(DeployError, match=r"postgres:19\.0-alpine"):
        host.pull(release)

    assert "docker pull" not in calls(tmp_path)


def test_only_missing_images_are_pulled(
    host: DockerHost, release: Release, install: Install, tmp_path: Path
) -> None:
    """A rollback must work while the registry is down."""
    install(
        "docker",
        f"""case "$*" in
          *--images*) echo "$HUB_IMAGE_CORE"; echo 'postgres:1@{DIGEST}';;
          "image inspect postgres"*) exit 1;;
        esac""",
    )

    host.pull(release)

    pulled = [line for line in calls(tmp_path).splitlines() if line.startswith("docker pull")]
    assert pulled == [f"docker pull --quiet postgres:1@{DIGEST}"]


def test_the_newest_release_is_read_by_its_digest(
    host: DockerHost, install: Install, tmp_path: Path
) -> None:
    (tmp_path / "manifest.json").write_text(manifest(), encoding="utf-8")
    install(
        "docker",
        f"""case "$1 $2" in
          "pull "*) echo 'Digest: {DIGEST}';;
          "create "*) echo container;;
          *container:/manifest.json) cp "{tmp_path}/manifest.json" "$3";;
          *container:/deploy) mkdir "$3";;
        esac""",
    )

    found = host.latest()

    assert found == Release(commit=COMMIT, digest=DIGEST, images={"core": CORE})
    assert f"docker create {PREFIX}-release@{DIGEST} none" in calls(tmp_path)
    assert "docker rm container" in calls(tmp_path)
    assert host.load(COMMIT, DIGEST) == found
    assert host.latest() == found
    assert calls(tmp_path).count("docker create") == 1


def test_a_release_from_another_commit_than_the_one_asked_for_is_refused(
    host: DockerHost, install: Install, tmp_path: Path
) -> None:
    (tmp_path / "manifest.json").write_text(manifest(), encoding="utf-8")
    install(
        "docker",
        f"""case "$1 $2" in
          "create "*) echo container;;
          *container:/manifest.json) cp "{tmp_path}/manifest.json" "$3";;
          *container:/deploy) mkdir "$3";;
        esac""",
    )

    with pytest.raises(DeployError, match="another commit"):
        host.load("f" * 40, DIGEST)


@pytest.mark.parametrize(
    ("volumes", "expected"),
    [("t6_postgres_data", True), ("", False), ("other_t6_postgres_data\nt6_postgres_data2", False)],
)
def test_a_server_without_the_data_volume_is_new(
    host: DockerHost, install: Install, volumes: str, *, expected: bool
) -> None:
    install("docker", f"echo '{volumes}'")

    assert host.has_data() is expected


def test_a_docker_that_does_not_answer_is_not_a_new_server(
    host: DockerHost, install: Install
) -> None:
    install("docker", "echo 'Cannot connect to the Docker daemon' >&2; exit 1")

    with pytest.raises(DeployError, match="Cannot connect"):
        host.has_data()


def postgres_answers(install: Install, *, table: str, users: str, ready: str = "exit 0") -> None:
    install(
        "docker",
        f"""case "$*" in
          *pg_isready*) {ready};;
          *to_regclass*) echo {table};;
          *EXISTS*) echo {users};;
        esac""",
    )


@pytest.mark.parametrize(
    ("table", "users", "expected"), [("f", "f", False), ("t", "f", False), ("t", "t", True)]
)
def test_postgres_says_whether_somebody_has_an_account(  # noqa: PLR0913, PLR0917
    host: DockerHost, install: Install, tmp_path: Path, table: str, users: str, *, expected: bool
) -> None:
    postgres_answers(install, table=table, users=users)

    assert host.has_users() is expected

    # The very container of the failed install: a new one could bring another Postgres.
    assert calls(tmp_path).splitlines()[0] == "docker start t6-postgres-1"
    assert " up " not in calls(tmp_path)
    assert readers_of(tmp_path, "core.users") == ({"core_svc"} if table == "t" else set())


@pytest.mark.parametrize(
    "script",
    [
        'case "$1" in start) echo "No such container" >&2; exit 1;; esac',
        'case "$*" in *pg_isready*) echo "no response" >&2; exit 2;; esac',
        'case "$*" in *psql*) echo "database hub does not exist" >&2; exit 2;; esac',
        "exit 0",
    ],
)
def test_a_postgres_that_does_not_answer_is_not_an_empty_one(
    host: DockerHost, install: Install, monkeypatch: pytest.MonkeyPatch, script: str
) -> None:
    monkeypatch.setattr(hub_deploy, "POSTGRES_START_SECONDS", 0.1)
    monkeypatch.setattr(hub_deploy, "HEALTH_POLL_SECONDS", 0.05)
    install("docker", script)

    with pytest.raises(DeployError):
        host.has_users()


# --- maintenance -----------------------------------------------------------------------------


@pytest.fixture
def server(config: Config, tmp_path: Path) -> Callable[..., int]:
    """The command line on a server where release `COMMIT` is installed."""
    backup = f'project = "t6"\nwork_dir = "{tmp_path}/work"\n'
    (tmp_path / "backup.toml").write_text(backup, encoding="utf-8")
    path = write_config(config, tmp_path / "deploy.toml")
    (tmp_path / "state").mkdir(exist_ok=True)
    state = State(current=COMMIT, installed={COMMIT: DIGEST})
    StateStore(tmp_path / "state" / "state.json").save(state)
    return lambda *args: main(["--config", str(path), *args])


def running_containers(install: Install, *, after_stop: str = "") -> None:
    listed = "p postgres\nc core\nw worker"
    install(
        "docker",
        f"""case "$*" in
          "ps --all"*) printf '{listed}\n';;
          ps*) printf 'p postgres\n{after_stop}';;
        esac""",
    )


def test_maintenance_stops_everything_but_postgres(
    server: Callable[..., int],
    install: Install,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    running_containers(install)

    assert server("maintenance") == 0
    assert "maintenance: on\n" in capsys.readouterr().out
    assert "docker stop c w\n" in calls(tmp_path)

    assert server("maintenance") == 0
    assert server("status") == 0
    assert "maintenance: on\n" in capsys.readouterr().out


def test_maintenance_is_not_ready_while_a_service_runs(
    server: Callable[..., int], install: Install, capsys: pytest.CaptureFixture[str]
) -> None:
    running_containers(install, after_stop="n new\n")

    assert server("maintenance") == 1

    assert "still runs" in capsys.readouterr().err
    assert server("status") == 0
    assert "maintenance: on\n" in capsys.readouterr().out


def test_maintenance_waits_for_the_backup_that_is_running(
    server: Callable[..., int],
    install: Install,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    running_containers(install)
    monkeypatch.setattr(hub_backup, "LOCK_WAIT_SECONDS", 0)

    with hub_backup.exclusive(tmp_path / "work"):
        assert server("maintenance") == 1

    assert not (tmp_path / "calls").exists()
    # Nothing new begins meanwhile, and the command can be repeated.
    assert hub_backup.in_maintenance(tmp_path / "work")
    assert server("maintenance") == 0


def test_the_timer_does_nothing_during_maintenance(
    server: Callable[..., int], install: Install, tmp_path: Path
) -> None:
    running_containers(install)
    hub_backup.begin_maintenance(tmp_path / "work")

    assert server("run") == 0
    assert server("rollback") == 1

    assert " up " not in calls(tmp_path)
    assert "docker stop c w\n" in calls(tmp_path)


def test_status_shows_the_maintenance_although_the_state_is_damaged(
    server: Callable[..., int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hub_backup.begin_maintenance(tmp_path / "work")
    (tmp_path / "state" / "state.json").write_text("{", encoding="utf-8")

    assert server("status") == 1

    assert "maintenance: on\n" in capsys.readouterr().out


def test_status_does_not_guess_about_the_maintenance(
    server: Callable[..., int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "work").write_text("not a directory", encoding="utf-8")

    assert server("status") == 0
    assert "maintenance: unknown" in capsys.readouterr().out
    assert server("run") == 1


@pytest.mark.usefixtures("sops", "release")
@pytest.mark.parametrize(("option", "migrated"), [([], True), (["--no-migrate"], False)])
def test_reinstall_ends_the_maintenance(  # noqa: PLR0913, PLR0917
    server: Callable[..., int],
    install: Install,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    option: list[str],
    *,
    migrated: bool,
) -> None:
    monkeypatch.setattr(DockerHost, "healthy", lambda _self, _release: True)
    monkeypatch.setattr(DockerHost, "pull", lambda _self, _release: None)
    compose_model(tmp_path, install, SERVICES)
    hub_backup.begin_maintenance(tmp_path / "work")

    assert server("reinstall", *option) == 0

    assert (" core-migrate\n" in calls(tmp_path)) is migrated
    assert not hub_backup.in_maintenance(tmp_path / "work")
    assert server("reinstall") == 1


def test_a_failed_backup_is_an_error(host: DockerHost) -> None:
    # The real script: with no Docker and no config it fails.
    with pytest.raises(DeployError, match="backup"):
        host.backup()


def test_a_message_that_cannot_be_sent_does_not_stop_the_deploy(
    host: DockerHost, capsys: pytest.CaptureFixture[str]
) -> None:
    host.notify("text")

    assert "could not send" in capsys.readouterr().err


@pytest.mark.usefixtures("sops", "install")
def test_files_of_other_releases_are_removed(
    host: DockerHost, release: Release, install: Install
) -> None:
    """Even when an image cannot be removed: the one of telegram-bot was never pulled."""
    host.decrypt(release)
    install("docker", "echo 'No such image' >&2; exit 1")
    other = Release(commit="f" * 40, digest=DIGEST, images={"core": f"{PREFIX}-core@{DIGEST}"})

    host.clean([(other.commit, other.digest)])

    assert not host.files(release).exists()
    assert not host.memory(release).exists()


# --- health ----------------------------------------------------------------------------------


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[str, dict[str, int]]]:
    """A web server that answers with the status given for each path."""
    answers: dict[str, int] = {"/hub/": 200, "/": 200}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.send_response(answers.get(self.path, 404))
            self.send_header("Location", "/")
            self.end_headers()

        def log_message(self, *_args: object) -> None: ...

    monkeypatch.setattr(hub_deploy, "HEALTH_POLL_SECONDS", 0.05)
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        yield f"http://127.0.0.1:{server.server_port}", answers
        server.shutdown()
        thread.join()


def containers(tmp_path: Path, install: Install, line: str) -> None:
    """`docker inspect` answers with `line`; N in it grows with every call."""
    counter = f"{tmp_path}/n"
    install(
        "docker",
        f"""case "$1" in
          ps) echo id;;
          inspect) echo x >> "{counter}"; echo '{line}' | sed "s/N/$(wc -l < "{counter}")/";;
        esac""",
    )


@pytest.mark.parametrize(
    ("status", "container", "expected"),
    [
        (200, "/core running 1 healthy", True),
        (502, "/core running 1 healthy", False),
        (302, "/core running 1 healthy", False),
        (200, "/worker running N -", False),
        (200, "/core restarting 1 -", False),
        (200, "/core running 0 unhealthy", False),
    ],
)
def test_a_release_is_healthy_when_it_answers_and_stays_up(  # noqa: PLR0913, PLR0917
    config: Config,
    release: Release,
    site: tuple[str, dict[str, int]],
    install: Install,
    tmp_path: Path,
    status: int,
    container: str,
    *,
    expected: bool,
) -> None:
    origin, answers = site
    answers["/hub/"] = status
    containers(tmp_path, install, container)
    host = DockerHost.from_config(replace(config, origin=origin))

    assert host.healthy(release) is expected


def test_an_optional_service_that_keeps_crashing_is_reported_but_blames_no_release(  # noqa: PLR0913, PLR0917
    config: Config,
    release: Release,
    site: tuple[str, dict[str, int]],
    install: Install,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`trading-worker` stops when the exchange does not answer: going back would not help."""
    origin, answers = site
    answers["/hub/"] = 200
    messages: list[str] = []
    monkeypatch.setattr(DockerHost, "notify", lambda _self, text: messages.append(text))
    lines = "/core running 0 healthy\\n/worker restarting N - optional"
    install("docker", f"case \"$1\" in ps) echo id;; inspect) printf '{lines}\\n';; esac")

    assert DockerHost.from_config(replace(config, origin=origin)).healthy(release)

    [message] = messages
    assert "worker" in message


HISTORY: Final = "0002 -> 0003 (head), third\n0001 -> 0002, second\n<base> -> 0001, first\n"


@pytest.mark.usefixtures("sops")
@pytest.mark.parametrize(
    ("version", "fits"), [("0003", True), ("0004", True), ("0002", False), ("", False)]
)
def test_an_older_schema_is_noticed_and_a_newer_one_is_fine(  # noqa: PLR0913, PLR0917
    host: DockerHost,
    release: Release,
    install: Install,
    tmp_path: Path,
    version: str,
    *,
    fits: bool,
) -> None:
    host.decrypt(release)
    command = ["alembic", "-c", "services/core/alembic.ini", "upgrade", "head"]
    job = {**SERVICES["core-migrate"]} | {
        "command": command,
        "environment": {"HUB_DB_USER": "core_svc"},
    }
    model = json.dumps({"services": SERVICES | {"core-migrate": job}})
    (tmp_path / "model.json").write_text(model, encoding="utf-8")
    install(
        "docker",
        f"""case "$*" in
          *" config "*) cat "{tmp_path}/model.json";;
          *" history") printf '{HISTORY}';;
          *to_regclass*) echo {"t" if version else "f"};;
          *version_num*) echo "{version}";;
        esac""",
    )

    with contextlib.nullcontext() if fits else pytest.raises(DeployError, match=r"core.*older"):
        host.check_schema(release)

    assert "core.alembic_version" in calls(tmp_path)
    assert readers_of(tmp_path, "core.alembic_version") == ({"core_svc"} if version else set())


@pytest.mark.parametrize(("found", "finished"), [("f", True), ("t", False)])
def test_a_restore_that_did_not_finish_is_remembered_by_postgres(  # noqa: PLR0913
    host: DockerHost, install: Install, tmp_path: Path, found: str, *, finished: bool
) -> None:
    install("docker", f'case "$*" in ps*) echo id;; *psql*) echo {found};; esac')

    with contextlib.nullcontext() if finished else pytest.raises(DeployError, match="make restore"):
        host.check_restore()

    assert hub_backup.RESTORE_MARK in calls(tmp_path)


def test_an_answer_that_is_not_http_is_not_healthy(
    config: Config, release: Release, install: Install, tmp_path: Path
) -> None:
    """Such as Traefik in the middle of its start. It must end in a rollback, not in a crash."""
    containers(tmp_path, install, "/core running 1 healthy")
    with socket.create_server(("127.0.0.1", 0)) as listener:

        def answer() -> None:
            with contextlib.suppress(OSError):  # closed at the end of the test
                while True:
                    connection, _ = listener.accept()
                    with connection:
                        connection.recv(1024)
                        connection.sendall(b"nonsense\r\n\r\n")

        threading.Thread(target=answer, daemon=True).start()
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"

        healthy = DockerHost.from_config(replace(config, origin=origin)).healthy(release)
        listener.shutdown(socket.SHUT_RDWR)

    assert healthy is False


# --- config and command line -----------------------------------------------------------------


def write_config(config: Config, path: Path) -> Path:
    lines = [f"{key} = {json.dumps(value)}" for key, value in asdict(config).items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_the_config_file_is_read(config: Config, tmp_path: Path) -> None:
    assert load_config(write_config(config, tmp_path / "deploy.toml")) == config


@pytest.mark.parametrize(
    "text", ["surprise = 1", "key_owner = '1'", "release = 'a/b:staging'", "origin = 'x'", "="]
)
def test_a_wrong_setting_is_refused(tmp_path: Path, text: str) -> None:
    path = tmp_path / "deploy.toml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(DeployError, match=r"deploy\.toml"):
        load_config(path)


@pytest.mark.usefixtures("install")
def test_status_names_what_runs_and_what_is_wrong(
    config: Config, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write_config(config, tmp_path / "deploy.toml")
    (tmp_path / "state").mkdir()
    bad = "b" * 40
    state = State(current=COMMIT, failed=frozenset({bad}), paused=True, installed={COMMIT: DIGEST})
    StateStore(tmp_path / "state" / "state.json").save(state)

    assert main(["--config", str(path), "status"]) == 0

    output = capsys.readouterr().out
    assert COMMIT in output
    assert bad in output
    assert "paused" in output


@pytest.mark.usefixtures("install")
def test_pause_and_resume_from_the_command_line(config: Config, tmp_path: Path) -> None:
    path = write_config(config, tmp_path / "deploy.toml")
    store = StateStore(tmp_path / "state" / "state.json")

    assert main(["--config", str(path), "pause"]) == 0
    assert store.load().paused
    assert main(["--config", str(path), "resume"]) == 0
    assert not store.load().paused


def test_a_rollback_goes_on_when_the_connection_is_gone(config: Config, tmp_path: Path) -> None:
    """Nobody reads the output: the command still ends by itself and with its own exit code."""
    path = write_config(config, tmp_path / "deploy.toml")
    script = [sys.executable, hub_deploy.__file__, "--config", str(path), "rollback"]
    reader, writer = os.pipe()
    os.close(reader)
    try:
        done = subprocess.run(script, stdout=writer, stderr=writer, check=False, timeout=60)
    finally:
        os.close(writer)

    assert done.returncode == 1


def test_a_commit_is_checked_before_it_is_used(config: Config, tmp_path: Path) -> None:
    path = write_config(config, tmp_path / "deploy.toml")

    with pytest.raises(SystemExit) as caught:
        main(["--config", str(path), "rollback", "--to", "main; reboot"])

    assert caught.value.code == 2
