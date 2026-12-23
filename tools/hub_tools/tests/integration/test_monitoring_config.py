"""Each tool checks its own configuration, in the same image the stack runs."""

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest
import yaml

pytestmark = pytest.mark.integration

ROOT: Final = Path(__file__).parents[4]
MONITORING: Final = ROOT / "deploy" / "monitoring"
OVERLAY: Final = ROOT / "deploy" / "compose" / "observability.yaml"
TIMEOUT_SECONDS: Final = 60
DOCKER_RUN: Final = ("docker", "run", "--rm", "--network", "none")


@dataclass(frozen=True, slots=True, kw_only=True)
class Check:
    service: str
    file: str
    entrypoint: str | None = None
    args: tuple[str, ...]


CHECKS: Final = (
    Check(
        service="prometheus",
        file="prometheus/prometheus.yaml",
        entrypoint="promtool",
        args=("check", "config", "/config/prometheus/prometheus.yaml"),
    ),
    Check(
        service="otel-collector",
        file="collector.yaml",
        args=("validate", "--config=/config/collector.yaml"),
    ),
    Check(
        service="loki",
        file="loki/loki.yaml",
        args=("-config.file=/config/loki/loki.yaml", "-verify-config"),
    ),
    Check(
        service="tempo",
        file="tempo.yaml",
        args=("-config.file=/config/tempo.yaml", "-config.verify=true"),
    ),
)


def run(check: Check, config: Path) -> subprocess.CompletedProcess[str]:
    image = yaml.safe_load(OVERLAY.read_text(encoding="utf-8"))["services"][check.service]["image"]
    entrypoint = ["--entrypoint", check.entrypoint] if check.entrypoint else []
    return subprocess.run(  # fixed argv, no shell
        [*DOCKER_RUN, "-v", f"{config}:/config:ro", *entrypoint, image, *check.args],
        capture_output=True,
        text=True,
        check=False,
        timeout=TIMEOUT_SECONDS,
    )


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.service)
def test_configuration_is_accepted_by_its_own_image(check: Check) -> None:
    done = run(check, MONITORING)

    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("check", CHECKS, ids=lambda c: c.service)
def test_a_misspelled_key_is_rejected(check: Check, tmp_path: Path) -> None:
    # Proves the check above reads the file, instead of passing whatever it is given.
    config = tmp_path / "monitoring"
    shutil.copytree(MONITORING, config)
    broken = config / check.file
    broken.write_text(broken.read_text(encoding="utf-8") + "\nmisspelled_key: 1\n", "utf-8")

    done = run(check, config)

    assert done.returncode != 0
    assert "misspelled_key" in done.stdout + done.stderr
