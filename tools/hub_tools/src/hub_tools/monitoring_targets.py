"""Write the list of services Prometheus scrapes, from the Compose profiles being started.

Prometheus reads the file again by itself (`file_sd_configs`), so no restart is needed.
"""

import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final, TypedDict

TARGETS_FILE: Final = Path("var/monitoring/targets.json")
APP_PORT: Final = 9464
TEMPORAL_PORT: Final = 9465
APP_ONLY: Final = {"app": APP_PORT}
WORKER: Final = {"app": APP_PORT, "temporal": TEMPORAL_PORT}
# Profiles without a Python process of their own (`web`, `e2e`, `observability`) are not listed.
PROCESSES: Final = {
    "learning": ("learning", APP_ONLY),
    "engine": ("learning-worker", WORKER),
    "trading": ("trading", APP_ONLY),
    "trading-worker": ("trading-worker", WORKER),
    "ops": ("ops", APP_ONLY),
    "ops-worker": ("ops-worker", WORKER),
    "telegram": ("telegram-bot", APP_ONLY),
}


class TargetGroup(TypedDict):
    """One entry of a Prometheus `file_sd` file."""

    targets: list[str]
    labels: dict[str, str]


def targets_for(profiles: Sequence[str]) -> list[TargetGroup]:
    """The processes these profiles start.

    Only services whose profile is on are expected to be up, so `up == 0` always means a fault.
    """
    processes = [("core", APP_ONLY), *(PROCESSES[p] for p in profiles if p in PROCESSES)]
    return [
        {"targets": [f"{service}:{port}"], "labels": {"service": service, "port": kind}}
        for service, ports in processes
        for kind, port in ports.items()
    ]


def main(argv: Sequence[str]) -> int:
    TARGETS_FILE.parent.mkdir(parents=True, exist_ok=True)
    TARGETS_FILE.write_text(json.dumps(targets_for(argv), indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
