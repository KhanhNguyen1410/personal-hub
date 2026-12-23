"""Stop `make up` when the alert bot's token or chat id is missing.

Without this check Compose only warns, Docker creates root-owned directories where the files should
be, and Alertmanager reports healthy while every alert is lost. Only the size is looked at, never
the content.

It also stops without a Grafana admin password: Grafana ignores an empty one and keeps admin/admin.
"""

import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

PROFILE: Final = "observability"
FILES: Final = ("alertmanager_bot_token", "alertmanager_chat_id")
DIRECTORY_ENV: Final = "HUB_ALERT_SECRETS_DIR"
# Both as in deploy/compose/observability.yaml, which resolves the path from its own directory.
DEFAULT_DIRECTORY: Final = "../../var/secrets"
COMPOSE_DIRECTORY: Final = Path("deploy/compose")
PASSWORD_ENV: Final = "HUB_GRAFANA_ADMIN_PASSWORD"
ENV_FILE: Final = Path(".env")


def missing_files(directory: Path) -> list[Path]:
    """The secret files that are absent, empty or not files."""
    paths = [directory / name for name in FILES]
    return [path for path in paths if not path.is_file() or path.stat().st_size == 0]


def has_grafana_password() -> bool:
    """As Compose reads it: the shell variable wins over `.env`."""
    if PASSWORD_ENV in os.environ:
        return bool(os.environ[PASSWORD_ENV])
    if not ENV_FILE.is_file():
        return False
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines()
    values = dict(line.split("=", 1) for line in lines if "=" in line)
    return bool(values.get(PASSWORD_ENV, "").strip())


def main(argv: Sequence[str]) -> int:
    if PROFILE not in argv:
        return 0
    if not has_grafana_password():
        sys.stderr.write(f"{PASSWORD_ENV} is empty; `make setup` generates it into .env.\n")
        return 1
    configured = os.environ.get(DIRECTORY_ENV) or DEFAULT_DIRECTORY
    missing = missing_files(Path(os.path.normpath(COMPOSE_DIRECTORY / configured)))
    if not missing:
        return 0
    names = "\n".join(f"  {path}" for path in missing)
    sys.stderr.write(
        f"Alerts could not be sent, these files are missing or empty:\n{names}\n"
        "Create them as described in docs/runbooks/alerts.md.\n"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
