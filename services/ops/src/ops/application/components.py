"""What `ops` can watch, and where each one answers."""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final


class Component(StrEnum):
    CORE = "core"
    LEARNING = "learning"
    TRADING = "trading"
    LEARNING_WORKER = "learning-worker"
    TRADING_WORKER = "trading-worker"


# A worker has no port to ask: it is alive when Temporal saw it take work (ADR-023). Everything
# else answers `/health/ready`.
TASK_QUEUES: Final[Mapping[Component, str]] = MappingProxyType(
    {Component.LEARNING_WORKER: "learning", Component.TRADING_WORKER: "trading"}
)
