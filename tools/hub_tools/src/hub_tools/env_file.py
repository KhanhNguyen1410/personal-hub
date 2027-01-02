"""Create the local ``.env`` file from ``.env.example`` and fill in generated secrets."""

import secrets
import sys
from collections.abc import Sequence
from pathlib import Path

# Client secrets of the service clients (`make seed-service-clients`), Grafana's admin password and
# the key that encrypts the 2FA secrets in the database.
# Random per machine, so they are generated here instead of sitting in `.env.example`.
GENERATED_SECRETS = (
    "HUB_SERVICE_SECRET_LEARNING_WORKER",
    "HUB_SERVICE_SECRET_TRADING_WORKER",
    "HUB_SERVICE_SECRET_OPS_WORKER",
    "HUB_SERVICE_SECRET_TELEGRAM_BOT",
    "HUB_GRAFANA_ADMIN_PASSWORD",
    "HUB_CORE_MFA_KEY",
)
SECRET_BYTES = 32


def ensure_env_file(example: Path, target: Path) -> bool:
    """Copy ``example`` to ``target`` unless ``target`` already exists.

    Returns True only when this call created the file.
    """
    # Read first: a missing example must not leave an empty target behind.
    content = example.read_bytes()
    try:
        # LEARN: mode "x" kiểm tra và tạo file trong một thao tác atomic.
        # JAVA≈: Files.createFile, ném FileAlreadyExistsException.
        with target.open("xb") as handle:
            handle.write(content)
    except FileExistsError:
        return False
    return True


def ensure_secrets(target: Path, names: Sequence[str]) -> list[str]:
    """Append a random value for every name ``target`` does not set yet.

    Returns the names that were added. An existing value, even a weak one, is left alone.
    """
    content = target.read_text(encoding="utf-8")
    defined = {line.split("=", 1)[0].strip() for line in content.splitlines() if "=" in line}
    missing = [name for name in names if name not in defined]
    if not missing:
        return []
    lines = [f"{name}={secrets.token_urlsafe(SECRET_BYTES)}\n" for name in missing]
    prefix = "" if not content or content.endswith("\n") else "\n"
    with target.open("a", encoding="utf-8") as handle:
        handle.write(prefix + "".join(lines))
    return missing


def main() -> int:
    target = Path(".env")
    created = ensure_env_file(Path(".env.example"), target)
    sys.stdout.write(".env created\n" if created else ".env already exists, its values are kept\n")
    # WATCH: chỉ in tên biến, không in giá trị secret.
    for name in ensure_secrets(target, GENERATED_SECRETS):
        sys.stdout.write(f"generated {name} in .env\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
