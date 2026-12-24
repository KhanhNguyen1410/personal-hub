"""`make staging-config`: the Compose configuration of staging, with placeholders for the secrets.

It is what `deploy/host/hub_deploy.py` runs on the server, without a key or a release at hand.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Final

import hub_deploy
from hub_tools.release_manifest import IMAGES
from hub_tools.staging_secrets import GENERATED

DEPLOY: Final = Path(__file__).parents[4] / "deploy"
PLACEHOLDER: Final = "/placeholder"  # an absolute path, because one of them is a folder to mount
IMAGE: Final = "ghcr.io/khanhnguyen1410/personal-hub-{name}@sha256:" + "0" * 64
TIMEOUT_SECONDS: Final = 60


def _variables() -> dict[str, str]:
    images = {hub_deploy.image_variable(name): IMAGE.format(name=name) for name in IMAGES}
    return dict.fromkeys([*GENERATED, hub_deploy.KEYS_VARIABLE], PLACEHOLDER) | images


def _render(output: str) -> str:
    # WATCH: không truyền cả os.environ: một HUB_* lạc trong shell sẽ thắng staging.env.
    env = {name: os.environ[name] for name in hub_deploy.PASSED_ON if name in os.environ}
    files = [part for name in hub_deploy.COMPOSE_FILES for part in ("--file", str(DEPLOY / name))]
    command = ["docker", "compose", "--env-file", str(DEPLOY / hub_deploy.PUBLIC_ENV), *files]
    result = subprocess.run(
        [*command, "config", "--format", output],
        env=env | _variables(),
        stdout=subprocess.PIPE,
        check=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )
    return result.stdout


def staging_config() -> dict[str, Any]:
    """The merged configuration, as Compose reads it."""
    config: dict[str, Any] = json.loads(_render("json"))
    return config


def main() -> int:
    """Print the merged configuration as YAML."""
    try:
        sys.stdout.write(_render("yaml"))
    except subprocess.CalledProcessError as err:
        return int(err.returncode)  # Compose has said why on stderr
    return 0


if __name__ == "__main__":
    sys.exit(main())
