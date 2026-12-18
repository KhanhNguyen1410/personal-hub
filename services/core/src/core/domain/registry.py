"""What the Hub knows about each service. Plain data."""

from dataclasses import dataclass
from enum import StrEnum


class ServiceStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True, kw_only=True)
class ServiceConfig:
    """One line of `registry.yaml`."""

    name: str
    url: str
    title: str
    icon: str
    order: int


@dataclass(frozen=True, slots=True, kw_only=True)
class MenuLink:
    label: str
    path: str


@dataclass(frozen=True, slots=True, kw_only=True)
class RegistryEntry:
    name: str
    title: str
    icon: str
    order: int
    status: ServiceStatus
    menu: tuple[MenuLink, ...]
