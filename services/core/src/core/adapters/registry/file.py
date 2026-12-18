"""Read `registry.yaml`: the static list of services the Hub knows about (ADR-006)."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from core.domain.errors import CoreError
from core.domain.registry import ServiceConfig


class RegistryFileError(CoreError):
    """`registry.yaml` is missing or malformed."""


class _Service(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    url: str
    title: str
    icon: str
    order: int


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    services: list[_Service]


def load_registry(path: Path) -> tuple[ServiceConfig, ...]:
    """Parse the file; a bad registry stops the service at startup."""
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        parsed = _File.model_validate(document)
    except (OSError, yaml.YAMLError, ValidationError) as err:
        message = f"cannot load registry {path}"
        raise RegistryFileError(message) from err
    names = [s.name for s in parsed.services]
    if len(names) != len(set(names)):
        message = f"duplicate service name in {path}"
        raise RegistryFileError(message)
    return tuple(ServiceConfig(**s.model_dump()) for s in parsed.services)
