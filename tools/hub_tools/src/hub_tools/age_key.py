"""`make age-key`: create the private age key that opens the staging secrets (ADR-007)."""

import sys
from pathlib import Path
from typing import Final

from hub_tools.sops import SecretsError, container_user, identity_path, run_docker

DOCKERFILE: Final = Path("deploy/docker/age.Dockerfile")
IMAGE: Final = "personal-hub-age:1.4.0"
PRIVATE_DIRECTORY: Final = 0o700


def build_image() -> str:
    """Build the age image, or find it in the cache, and return its id."""
    # An empty build context: the Dockerfile needs no file of the repository.
    result = run_docker(
        ["build", "--quiet", "--tag", IMAGE, "-"], stdin=DOCKERFILE.read_text(encoding="utf-8")
    )
    return result.stdout.strip()


def create_key(path: Path) -> str:
    """Write a new private key to `path` (mode 0600) and return its public half.

    Raises:
        SecretsError: `path` exists. Losing a key means losing what was encrypted for it.
    """
    if path.exists():
        message = f"{path} already exists, it is left alone"
        raise SecretsError(message)
    image = build_image()
    path.parent.mkdir(mode=PRIVATE_DIRECTORY, parents=True, exist_ok=True)
    result = run_docker(
        [
            *("run", "--rm", "--network", "none", "--user", container_user()),
            *("-v", f"{path.parent.absolute()}:/keys", image, "-o", f"/keys/{path.name}"),
        ]
    )
    # The private half went to the file only; age-keygen reports the public one on stderr.
    return result.stderr.strip().removeprefix("Public key: ")


def main() -> int:
    path = identity_path()
    try:
        public = create_key(path)
    except SecretsError as err:
        sys.stderr.write(f"age key: {err}\n")
        return 1
    sys.stdout.write(
        f"private key written to {path}\n"
        "Copy that file into your password manager now: without it the secrets are lost.\n"
        f"Public key, for .sops.yaml:\n{public}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
