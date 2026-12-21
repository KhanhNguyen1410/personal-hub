"""Shared by the integration tests of the HTTP API."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.types import ASGIApp

from hub_common.testing.tokens import TokenFactory

ISSUER = "https://hub.test/api/core"
JWKS_URL = "http://core.test/.well-known/jwks.json"
DEFAULT_SCOPES = ("learning:read", "learning:write")


@dataclass(frozen=True, slots=True)
class LearningApi:
    client: AsyncClient
    engine: AsyncEngine
    tokens: TokenFactory
    auth: Callable[..., dict[str, str]]
    files_dir: Path
    app: ASGIApp
