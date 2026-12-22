"""A real Postgres in Docker, set up by the same image and script as Compose.

Nothing here skips when Docker is missing: the tests must fail then.
"""

import time
from pathlib import Path

import yaml
from testcontainers.core.container import DockerContainer

COMPOSE_DIR = Path(__file__).parents[5] / "deploy" / "compose"
SCRIPT = COMPOSE_DIR / "postgres" / "provision-db.sh"
INIT_SCRIPT = "/docker-entrypoint-initdb.d/10-provision-db.sh"
STARTUP_TIMEOUT_SECONDS = 30
POLL_INTERVAL_SECONDS = 0.5
DATABASE_NAME = "hub"
POSTGRES_PORT = 5432
PASSWORDS = {
    "core": "p@ss/w:rd'",  # the characters that break naive URL and SQL quoting
    "learning": "test_learning",
    "trading": "test_trading",
    "ops": "test_ops",
}
# Temporal is not a Hub service: its own role owns two databases instead of a schema in `hub`.
TEMPORAL_ROLE = "temporal"
TEMPORAL_PASSWORD = "test_temporal"
TEMPORAL_DATABASES = ("temporal", "temporal_visibility")


class PostgresStartError(RuntimeError):
    """The container did not become usable in time."""


def compose_image() -> str:
    compose = yaml.safe_load((COMPOSE_DIR / "compose.yaml").read_text(encoding="utf-8"))
    image: str = compose["services"]["postgres"]["image"]
    return image


def postgres_container() -> DockerContainer:
    """Build, but do not start, a container that provisions roles like Compose does."""
    # WATCH: mount một file không tồn tại thì Docker tự tạo thư mục trùng tên trên host.
    if not SCRIPT.is_file():
        message = f"provision script is missing: {SCRIPT}"
        raise PostgresStartError(message)
    container = DockerContainer(compose_image()).with_exposed_ports(POSTGRES_PORT)
    container.with_envs(
        POSTGRES_USER="postgres",
        POSTGRES_PASSWORD="test_superuser",  # throwaway test container
        POSTGRES_DB=DATABASE_NAME,
        HUB_DB_SERVICES=" ".join(PASSWORDS),
        HUB_DB_PASSWORD_TEMPORAL=TEMPORAL_PASSWORD,
        **{f"HUB_DB_PASSWORD_{name.upper()}": value for name, value in PASSWORDS.items()},
    )
    # WATCH: testcontainers lưu volume theo host path; mount cùng một file lần hai sẽ đè lần một.
    container.with_volume_mapping(SCRIPT, INIT_SCRIPT)
    return container


def _can_log_in(container: DockerContainer) -> bool:
    # LEARN: đăng nhập bằng psql trong container: không cần driver ở phía test, và chỉ thành
    # công khi `provision-db.sh` đã tạo xong role (Postgres nhận kết nối trước đó, ở lần init).
    command = [
        "env",
        f"PGPASSWORD={PASSWORDS['core']}",
        "psql",
        "-h",
        "127.0.0.1",
        "-U",
        "core_svc",
        "-d",
        DATABASE_NAME,
        "-c",
        "SELECT 1",
    ]
    code, _ = container.get_wrapped_container().exec_run(command)
    return bool(code == 0)


def wait_until_provisioned(container: DockerContainer) -> None:
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while not _can_log_in(container):
        if time.monotonic() > deadline:
            logs = b"".join(container.get_logs()).decode(errors="replace")
            message = f"core_svc cannot log in\n{logs[-2000:]}"
            raise PostgresStartError(message)
        time.sleep(POLL_INTERVAL_SECONDS)


def start_postgres() -> DockerContainer:
    """Start a provisioned server. The caller must `stop()` it (or use it as a context manager)."""
    container = postgres_container().start()
    try:
        wait_until_provisioned(container)
    except PostgresStartError:
        container.stop()
        raise
    return container
