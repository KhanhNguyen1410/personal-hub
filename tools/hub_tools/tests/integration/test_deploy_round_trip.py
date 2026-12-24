"""Releases from a real registry, on a real Compose project: up, fail, go back, roll back, reboot.

The project is a small stand-in for staging (`deploy/compose/staging.yaml`) that follows the same
contract, with the real Postgres, the real provisioning script, the real backup and real `sops`.
"""

import hashlib
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import pytest

import hub_backup
import hub_deploy
from hub_tools.age_key import build_image, create_key
from hub_tools.sops import SOPS_IMAGE

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
REGISTRY_IMAGE: Final = (
    "registry:3@sha256:5632e29d4a6e320ed59c1a137df0eb5180f5902d27f737f7ff0e337b5c4efa04"
)
# The Python of the server (Ubuntu 24.04).
SERVER_PYTHON: Final = (
    "python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76"
)
POSTGRES: Final = (
    "postgres:19.0-alpine@sha256:c11abae8b93955fd349fc6aa13cb13b950b8dd7a9317ed11d48f87446a2e641b"
)
TIMEOUT_SECONDS: Final = 600

CORE_DOCKERFILE: Final = f"""\
FROM {SERVER_PYTHON}
COPY app /app
WORKDIR /app
ARG STATUS=200 CRASH=no
ENV STATUS=$STATUS CRASH=$CRASH
CMD ["python", "server.py"]
"""
SERVER: Final = """\
import hashlib, json, os, pathlib
from http.server import BaseHTTPRequestHandler, HTTPServer

keys = {path.name: path.read_text() for path in pathlib.Path("/keys").glob("*.pem")}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        clients = pathlib.Path("/tmp/clients")
        facts = {
            "keys": sorted(keys),
            "marker": pathlib.Path("/deploy/marker").read_text(),
            "password": hashlib.sha256(os.environ["PASSWORD"].encode()).hexdigest(),
            "clients": clients.read_text().split() if clients.exists() else [],
        }
        self.send_response(int(os.environ["STATUS"]) if self.path == "/hub/" else 200)
        self.end_headers()
        self.wfile.write(json.dumps(facts).encode())


HTTPServer(("", 8000), Handler).serve_forever()
"""
FAKE_CLI: Final = """\
import hashlib, os, sys

args = sys.argv
secret = os.environ[args[args.index("--secret-env") + 1]]
with open("/tmp/clients", "a") as out:
    client = args[args.index("--client-id") + 1]
    print(client + ":" + hashlib.sha256(secret.encode()).hexdigest(), file=out)
"""
WORKER: Final = """\
import os, sys, time

if os.environ["CRASH"] == "yes":
    sys.exit("this worker never comes up")
time.sleep(100000)
"""
# Like Alembic: a database from the future is an error, not something to undo.
MIGRATE_DOCKERFILE: Final = f"""\
FROM {POSTGRES}
ARG VERSION
ENV VERSION=$VERSION
COPY migrate.sh /migrate.sh
ENTRYPOINT ["sh", "/migrate.sh"]
"""
MIGRATE: Final = """\
set -eu
run() { psql -XAtq -v ON_ERROR_STOP=1 -h postgres -U core_svc -d hub "$@"; }
run -c 'CREATE TABLE IF NOT EXISTS schema_version (n int)'
now=$(run -c 'SELECT coalesce(max(n), 0) FROM schema_version')
[ "$now" -le "$VERSION" ] || { echo "Can't locate revision $now" >&2; exit 1; }
run -c "INSERT INTO schema_version VALUES ($VERSION)"
run -c 'CREATE TABLE IF NOT EXISTS users (id int)'
for db in temporal temporal_visibility; do
  PGPASSWORD=$TEMPORAL_PASSWORD psql -Xq -v ON_ERROR_STOP=1 -h postgres -U temporal -d "$db" \
    -c 'CREATE TABLE IF NOT EXISTS schema_version (n int)'
done
"""
COMPOSE: Final = f"""\
services:
  postgres:
    image: {POSTGRES.split("@", maxsplit=1)[0]}
    environment:
      POSTGRES_PASSWORD: ${{HUB_POSTGRES_SUPERUSER_PASSWORD:?}}
      POSTGRES_USER: postgres
      POSTGRES_DB: hub
      HUB_DB_SERVICES: core
      HUB_DB_PASSWORD_CORE: ${{HUB_DB_PASSWORD_CORE:?}}
      HUB_DB_PASSWORD_TEMPORAL: ${{HUB_DB_PASSWORD_TEMPORAL:?}}
    volumes:
      - postgres_data:/var/lib/postgresql
      - ./postgres:/docker-entrypoint-initdb.d:ro
    healthcheck:
      test: ["CMD", "pg_isready", "-h", "127.0.0.1", "-U", "postgres"]
      interval: 1s
      timeout: 3s
      retries: 60
  core-migrate:
    image: ${{HUB_IMAGE_SCHEMA:?}}
    restart: "no"
    environment:
      PGPASSWORD: ${{HUB_DB_PASSWORD_CORE:?}}
      TEMPORAL_PASSWORD: ${{HUB_DB_PASSWORD_TEMPORAL:?}}
    depends_on:
      postgres: {{condition: service_healthy}}
  core:
    build: .
    image: ${{HUB_IMAGE_CORE:?}}
    user: ${{HUB_TEST_UID:?}}
    environment:
      PASSWORD: ${{HUB_DB_PASSWORD_CORE:?}}
    ports: ["127.0.0.1:${{HUB_TEST_PORT:?}}:8000"]
    volumes:
      - ../:/deploy:ro
      - learning_files:/data
    depends_on:
      core-migrate: {{condition: service_completed_successfully}}
  namespace:
    image: ${{HUB_IMAGE_CORE:?}}
    restart: "no"
    command: ["python", "-c", "print('namespace')"]
    depends_on:
      core: {{condition: service_started}}
  worker:
    image: ${{HUB_IMAGE_CORE:?}}
    command: ["python", "worker.py"]
    profiles: [engine]
    depends_on:
      namespace: {{condition: service_completed_successfully}}
  not-on-staging:
    image: postgres:latest
    profiles: [telegram]
volumes:
  postgres_data:
  learning_files:
"""
STAGING: Final = f"""\
services:
  postgres:
    image: {POSTGRES}
    restart: unless-stopped
    stop_grace_period: 1s
  core-migrate:
    labels: {{hub.deploy.step: migrate}}
  core:
    build: !reset null
    restart: unless-stopped
    stop_grace_period: 1s
    volumes:
      - ${{HUB_CORE_KEYS_HOST_DIR:?}}:/keys:ro
  namespace:
    labels: {{hub.deploy.step: setup}}
  worker:
    restart: unless-stopped
    stop_grace_period: 1s
"""
RULES: Final = {
    "health": [{"path": "/", "status": 200}, {"path": "/hub/", "status": 200}],
    "service_clients": [
        {"client_id": "worker", "secret_env": "HUB_SERVICE_SECRET_WORKER", "scopes": ["a:b"]}
    ],
}


def run(*args: str, stdin: str = "", check: bool = True) -> str:
    result = subprocess.run(
        args, input=stdin, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
    )
    assert not check or result.returncode == 0, f"{args[:4]}: {result.stderr}"
    return result.stdout


def digest_of(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@dataclass(frozen=True, slots=True, kw_only=True)
class Published:
    commit: str
    secrets: Mapping[str, str] = field(repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class Staging:
    """A registry, the CI that publishes into it and the server that follows it."""

    directory: Path
    registry: str
    project: str
    port: int
    recipient: str
    images: list[str] = field(default_factory=list)

    @property
    def release_image(self) -> str:
        return f"{self.registry}/{self.project}-release"

    def _build(self, name: str, dockerfile: str, folder: Path, **args: object) -> str:
        """Build and push; returns the reference by digest."""
        (folder / "Dockerfile").write_text(dockerfile, encoding="utf-8")
        tag = f"{self.registry}/{self.project}-{name}:{uuid.uuid4().hex}"
        options = [
            part for key, value in args.items() for part in ("--build-arg", f"{key}={value}")
        ]
        run("docker", "build", "--quiet", "--tag", tag, *options, str(folder))
        self.images.append(tag)
        pushed = run("docker", "push", tag)
        digest = pushed.rsplit("digest: ", 1)[1].split()[0]
        run("docker", "image", "rm", tag)  # the server must really fetch it
        return f"{tag.rsplit(':', 1)[0]}@{digest}"

    def publish(self, version: int, *, status: int = 200, crash: str = "no") -> Published:
        """What CI does for a commit: images first, then the release, then the pointer."""
        folder = self.directory / f"ci-{version}"
        app = folder / "core" / "app"
        (app / "core" / "adapters").mkdir(parents=True)
        for name, text in (("server.py", SERVER), ("worker.py", WORKER)):
            (app / name).write_text(text, encoding="utf-8")
        (app / "core" / "adapters" / "cli.py").write_text(FAKE_CLI, encoding="utf-8")
        (folder / "schema").mkdir()
        (folder / "schema" / "migrate.sh").write_text(MIGRATE, encoding="utf-8")
        images = {
            "core": self._build(
                "core", CORE_DOCKERFILE, folder / "core", STATUS=status, CRASH=crash
            ),
            "schema": self._build("schema", MIGRATE_DOCKERFILE, folder / "schema", VERSION=version),
        }
        commit = digest_of(f"{self.project} {version}")[:40]
        secrets = self._release_files(folder / "release", version)
        manifest = {"version": 1, "commit": commit, "images": images}
        (folder / "release" / "release-manifest.json").write_text(json.dumps(manifest))
        dockerfile = str(ROOT / "deploy" / "release" / "Dockerfile")
        for tag in (f"{self.release_image}:{commit}", f"{self.release_image}:staging"):
            run("docker", "build", "-q", "-f", dockerfile, "-t", tag, str(folder / "release"))
            run("docker", "push", tag)
            run("docker", "image", "rm", tag)
        return Published(commit=commit, secrets=secrets)

    def _release_files(self, folder: Path, version: int) -> dict[str, str]:
        compose = folder / "deploy" / "compose"
        compose.mkdir(parents=True)
        (compose / "compose.yaml").write_text(COMPOSE, encoding="utf-8")
        (compose / "staging.yaml").write_text(STAGING, encoding="utf-8")
        shutil.copytree(ROOT / "deploy" / "compose" / "postgres", compose / "postgres")
        public = {"HUB_TEST_PORT": self.port, "HUB_TEST_UID": os.getuid()}
        lines = [f"{name}={value}" for name, value in public.items()]
        (compose / "staging.env").write_text("\n".join([*lines, "COMPOSE_PROFILES=engine", ""]))
        (folder / "deploy" / "marker").write_text(str(version), encoding="utf-8")
        (folder / "deploy" / "staging.json").write_text(json.dumps(RULES), encoding="utf-8")
        # Every release has other values, with the characters that go wrong most easily.
        env = {
            name: f'it\'s ${{HOME}} $1 "{uuid.uuid4().hex}" #{version}'
            for name in (
                *("HUB_POSTGRES_SUPERUSER_PASSWORD", "HUB_DB_PASSWORD_CORE"),
                *("HUB_DB_PASSWORD_TEMPORAL", "HUB_SERVICE_SECRET_WORKER"),
            )
        }
        keys = {f"key-{version}": f"fake key {uuid.uuid4().hex}\nsecond line\n"}
        (folder / "deploy" / "secrets").mkdir()
        # Not the rules of the repository, which are for its two real recipients.
        encrypt = [
            "sops",
            "--config",
            "/dev/null",
            "encrypt",
            "--age",
            self.recipient,
            "--input-type",
            "json",
        ]
        encrypt += ["--output-type", "yaml", "--filename-override", "staging.enc.yaml"]
        encrypted = run(*encrypt, stdin=json.dumps({"env": env, "core_signing_keys": keys}))
        (folder / "deploy" / "secrets" / "staging.enc.yaml").write_text(encrypted, encoding="utf-8")
        return env | keys

    def server(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run the script as systemd, or a person over SSH, does."""
        script = [sys.executable, hub_deploy.__file__, "--config"]
        return subprocess.run(
            [*script, str(self.directory / "deploy.toml"), *args],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )

    def answer(self) -> dict[str, Any]:
        """What visitors get now."""
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=10) as page:
            facts: dict[str, Any] = json.loads(page.read())
            return facts

    def sql(self, query: str) -> str:
        psql = ["psql", "-XAtq", "-U", "postgres", "-d", "hub", "-c", query]
        return run("docker", "exec", f"{self.project}-postgres-1", *psql).strip()

    def running(self) -> set[str]:
        label = f"label=com.docker.compose.project={self.project}"
        service = '{{.Label "com.docker.compose.service"}}'
        return set(run("docker", "ps", "--filter", label, "--format", service).split())

    def backup(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run the backup script as its timer, or a deploy, does."""
        script = [sys.executable, hub_backup.__file__, "--config"]
        return subprocess.run(
            [*script, str(self.directory / "backup.toml"), "run", *args],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )

    def backups(self) -> list[str]:
        return sorted(path.name for path in (self.directory / "backups").iterdir())


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def start_registry(name: str) -> str:
    """A registry on the loopback of the Docker engine, the only plain-HTTP one it accepts."""
    # WATCH: với Docker Desktop, engine nằm trong máy ảo khác nên không thấy 127.0.0.1 của WSL. Chạy
    # `--network host` thì registry nghe ngay trên loopback của engine; trên runner cũng đúng.
    for _ in range(5):
        address = f"127.0.0.1:{random.randint(20000, 29999)}"
        container = ["docker", "run", "--detach", "--rm", "--name", name, "--network", "host"]
        run(*container, "-e", f"REGISTRY_HTTP_ADDR={address}", REGISTRY_IMAGE)
        time.sleep(2)
        if run("docker", "ps", "--quiet", "--filter", f"name={name}", check=False):
            return address
    pytest.fail("no free port for the registry")


@pytest.fixture(scope="module")
def programs(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The real `sops` and `age`, taken out of the images the other tools use."""
    directory = tmp_path_factory.mktemp("bin")
    for image, inside in ((SOPS_IMAGE, "/usr/local/bin/sops"), (build_image(), "/age")):
        container = run("docker", "create", image).strip()
        try:
            run("docker", "cp", f"{container}:{inside}", str(directory))
        finally:
            run("docker", "rm", container)
    return directory


@pytest.fixture
def staging(tmp_path: Path, programs: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Staging]:
    monkeypatch.setenv("PATH", str(programs), prepend=":")
    name = f"hub-t6-{uuid.uuid4().hex[:8]}"
    recipient = create_key(tmp_path / "age.key")
    (tmp_path / "recipients.txt").write_text(recipient + "\n", encoding="utf-8")
    (tmp_path / "backups").mkdir()
    (tmp_path / "backup.toml").write_text(
        f'project = "{name}"\ntarget = "{tmp_path}/backups"\nwork_dir = "{tmp_path}/backup-work"\n'
        f'recipients_file = "{tmp_path}/recipients.txt"\nbot_token_file = "{tmp_path}/none"\n',
        encoding="utf-8",
    )
    found = Staging(
        directory=tmp_path,
        registry=start_registry(f"{name}-registry"),
        project=name,
        port=free_port(),
        recipient=recipient,
    )
    (tmp_path / "deploy.toml").write_text(
        f'release = "{found.release_image}:staging"\norigin = "http://127.0.0.1:{found.port}"\n'
        f'state_dir = "{tmp_path}/state"\nrun_dir = "{tmp_path}/run"\n'
        f'age_key_file = "{tmp_path}/age.key"\nbackup_config = "{tmp_path}/backup.toml"\n'
        f"key_owner = {os.getuid()}\nhealth_timeout = 15\nsettle_seconds = 3\n",
        encoding="utf-8",
    )
    try:
        yield found
    finally:
        run("docker", "compose", "--project-name", name, "down", "--volumes", check=False)
        run("docker", "rm", "--force", f"{name}-registry", check=False)
        listed = run("docker", "images", "--digests", "--format", "{{.Repository}}@{{.Digest}}")
        for image in {line for line in listed.splitlines() if f"/{name}-" in line}:
            run("docker", "image", "rm", "--force", image, check=False)


def test_releases_go_up_fail_go_back_and_roll_back(staging: Staging) -> None:  # noqa: PLR0915
    output = []

    def server(*args: str, code: int = 0) -> str:
        done = staging.server(*args)
        output.append(done.stdout + done.stderr)
        assert done.returncode == code, output[-1]
        return output[-1]

    # The first release, on a server without data.
    first = staging.publish(1)
    assert "installed" in server("run")
    facts = staging.answer()
    assert facts["marker"] == "1"
    assert facts["keys"] == ["key-1.pem"]
    assert facts["password"] == digest_of(first.secrets["HUB_DB_PASSWORD_CORE"])
    assert facts["clients"] == [f"worker:{digest_of(first.secrets['HUB_SERVICE_SECRET_WORKER'])}"]
    assert staging.backups() == []
    assert "nothing new" in server("run")

    # A release that answers with an error: back to the first one, which runs no migration.
    second = staging.publish(2, status=500)
    log = server("run", code=1)
    assert "/hub/ answered 500, not 200" in log
    assert staging.answer()["marker"] == "1"
    assert staging.sql("SELECT max(n) FROM core.schema_version") == "2"
    assert len(staging.backups()) == 1
    assert "marked as failed" in server("run")
    assert staging.answer()["password"] == digest_of(first.secrets["HUB_DB_PASSWORD_CORE"])

    # A release whose worker never stays up, although every page answers.
    third = staging.publish(3, crash="yes")
    server("run", code=1)
    assert staging.answer()["marker"] == "1"

    # A good one, with new passwords for everything.
    fourth = staging.publish(4)
    assert "installed" in server("run")
    facts = staging.answer()
    assert (facts["marker"], facts["keys"]) == ("4", ["key-4.pem"])
    assert len(staging.backups()) == 3

    # By hand back to the first one, with its own files, keys and passwords.
    log = server("rollback")
    assert f"current:  {first.commit}" in log
    assert "updates:  paused" in log
    facts = staging.answer()
    assert (facts["marker"], facts["keys"]) == ("1", ["key-1.pem"])
    assert facts["password"] == digest_of(first.secrets["HUB_DB_PASSWORD_CORE"])
    assert staging.sql("SELECT max(n) FROM core.schema_version") == "4"
    login = f"PGPASSWORD={first.secrets['HUB_DB_PASSWORD_CORE']}"
    connect = ["psql", "-h", staging.project + "-postgres-1", "-U", "core_svc", "-d", "hub"]
    network = ["--network", f"{staging.project}_default", "--env", login]
    run("docker", "run", "--rm", *network, POSTGRES, *connect, "-c", "SELECT 1")
    assert "updates are paused" in server("run")

    # A reboot empties the memory. The containers alone could not start again.
    run("docker", "compose", "--project-name", staging.project, "stop")
    hub_deploy._remove_tree(staging.directory / "run")
    assert "started again" in server("run")
    assert staging.answer()["marker"] == "1"

    secrets = [value for item in (first, second, third, fourth) for value in item.secrets.values()]
    assert not [value for value in secrets if value in "".join(output)]
    kept = [path for path in (staging.directory / "state").rglob("*") if path.is_file()]
    assert not [path for path in kept for value in secrets if value.encode() in path.read_bytes()]


def test_a_restored_database_gets_its_schema_back_before_the_services(  # noqa: PLR0915
    staging: Staging,
) -> None:
    def server(*args: str, code: int = 0) -> str:
        done = staging.server(*args)
        assert done.returncode == code, done.stdout + done.stderr
        return done.stdout + done.stderr

    staging.publish(1)
    server("run")
    second = staging.publish(2)
    server("run")
    backups = staging.backups()

    assert "maintenance: on" in server("maintenance")
    assert staging.running() == {"postgres"}
    # What `make restore` leaves behind: an older schema, and accounts of that time.
    staging.sql("DELETE FROM core.schema_version WHERE n > 1")
    # A reboot in the middle, a new release and both timers: nothing may touch the database.
    hub_deploy._remove_tree(staging.directory / "run")
    staging.publish(3)
    assert "maintenance" in server("run")
    server("rollback", code=1)
    assert staging.backup().returncode == 0
    assert staging.backup("--kind", "deploy").returncode == 1
    assert staging.running() == {"postgres"}
    assert staging.backups() == backups
    assert staging.sql("SELECT max(n) FROM core.schema_version") == "1"

    assert "maintenance: off" in server("reinstall")

    assert staging.sql("SELECT max(n) FROM core.schema_version") == "2"
    facts = staging.answer()
    assert facts["marker"] == "2"
    assert f"worker:{digest_of(second.secrets['HUB_SERVICE_SECRET_WORKER'])}" in facts["clients"]
    assert staging.running() == {"postgres", "core", "worker"}
    # The timer is back at work, with a backup of what was restored.
    assert "installed" in server("run")
    assert len(staging.backups()) == len(backups) + 1

    # After a rollback the backups hold a newer schema than the release that runs.
    server("rollback")
    server("maintenance")
    assert "Can't locate revision 3" in server("reinstall", code=1)
    assert staging.running() == {"postgres"}
    assert "maintenance: on" in server("status")
    server("reinstall", "--no-migrate")
    assert staging.answer()["marker"] == "2"
    assert staging.sql("SELECT max(n) FROM core.schema_version") == "3"


def test_accounts_made_after_a_failed_first_install_are_backed_up(staging: Staging) -> None:
    staging.publish(1, status=500)
    assert staging.server("run").returncode == 1
    staging.publish(2, status=500)
    assert staging.server("run").returncode == 1
    assert staging.backups() == []  # nobody has an account yet
    staging.sql("INSERT INTO core.users VALUES (1)")
    run("docker", "stop", f"{staging.project}-postgres-1")
    staging.publish(3)

    done = staging.server("run")

    assert done.returncode == 0, done.stderr
    assert len(staging.backups()) == 1
    assert staging.sql("SELECT count(*) FROM core.users") == "1"


def test_a_missing_image_changes_nothing(staging: Staging) -> None:
    """The release is there but the registry lost an image: before the first change."""
    staging.publish(1)
    assert staging.server("run").returncode == 0
    broken = staging.publish(2)
    folder = staging.directory / "ci-2" / "release"
    manifest = json.loads((folder / "release-manifest.json").read_text(encoding="utf-8"))
    name = manifest["images"]["core"].split("@")[0]
    manifest["images"]["core"] = f"{name}@sha256:{'0' * 64}"
    (folder / "release-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    tag = f"{staging.release_image}:staging"
    dockerfile = str(ROOT / "deploy" / "release" / "Dockerfile")
    run("docker", "build", "-q", "-f", dockerfile, "-t", tag, str(folder))
    run("docker", "push", tag)
    run("docker", "image", "rm", tag)

    done = staging.server("run")

    assert done.returncode == 1
    assert "nothing was changed" in done.stderr
    assert f"pull {broken.commit[:7]}" in done.stderr
    assert staging.answer()["marker"] == "1"
    assert staging.backups() == []


# --- on the Python of the server --------------------------------------------------------------

FAKE_DOCKER: Final = """\
#!/bin/sh
echo "$*" >> /calls
case "$*" in
  "pull "*) echo "Digest: sha256:$(printf '%064d' 1)";;
  "create "*) echo container;;
  *container:/manifest.json*) cp /release/manifest.json "$3";;
  *container:/deploy*) cp -r /release/deploy "$3";;
  *--images*) echo "$HUB_IMAGE_CORE";;
  *" config "*) echo '{"services": {"postgres": {}, "core": {}}}';;
  *--format*) echo '/core running 0 healthy';;
  ps*) echo id;;
esac
"""
FAKE_SOPS: Final = """\
#!/bin/sh
echo '{"env": {"HUB_A": "clear"}, "core_signing_keys": {"k1": "clear"}}'
"""
SHOW: Final = """\
python3 -m http.server 8000 --bind 127.0.0.1 --directory /release 2>/dev/null &
sleep 1
python3 /hub/hub_deploy.py --config /deploy.toml run || exit 1
stat -c '%a %u %n' /run/hub /run/hub/* /run/hub/*/* /run/hub/*/keys/*
grep -rl clear /var/lib/hub && exit 1
python3 /hub/hub_deploy.py --config /deploy.toml status
"""


def test_the_script_runs_as_root_on_the_python_of_the_server(tmp_path: Path) -> None:
    image = f"ghcr.io/khanhnguyen1410/personal-hub-core@sha256:{'a' * 64}"
    manifest = {"version": 1, "commit": "c" * 40, "images": {"core": image}}
    rules = {"health": [{"path": "/", "status": 200}], "service_clients": []}
    files = {
        "release/manifest.json": json.dumps(manifest),
        "release/deploy/staging.json": json.dumps(rules),
        "release/deploy/secrets/staging.enc.yaml": "env:\n    HUB_A: ENC[x]\n",
        "deploy.toml": 'origin = "http://127.0.0.1:8000"\nsettle_seconds = 0\n'
        'backup_config = "/backup.toml"\n',
        "backup.toml": "",
        "docker": FAKE_DOCKER,
        "sops": FAKE_SOPS,
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    mounts = {name: f"/{name}" for name in ("release", "deploy.toml", "backup.toml")}
    mounts |= {name: f"/usr/local/bin/{name}" for name in ("docker", "sops")}
    volumes = [
        part for name, inside in mounts.items() for part in ("-v", f"{tmp_path}/{name}:{inside}:ro")
    ]
    volumes += ["-v", f"{ROOT}/deploy/host:/hub:ro", "--tmpfs", "/run", "--network", "none"]

    shown = run("docker", "run", "--rm", *volumes, SERVER_PYTHON, "sh", "-c", SHOW)

    folder = f"/run/hub/{'c' * 40}-{'0' * 12}"
    assert "700 0 /run/hub\n" in shown
    assert f"600 0 {folder}/env\n" in shown
    assert f"500 10001 {folder}/keys\n" in shown
    assert f"400 10001 {folder}/keys/k1.pem\n" in shown
    assert f"current:  {'c' * 40}" in shown
