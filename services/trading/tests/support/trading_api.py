"""Shared by the integration tests of the HTTP API."""

from collections.abc import Callable
from dataclasses import dataclass

from fake_starter import FakeKillSwitchStarter
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.types import ASGIApp

from hub_common.testing.tokens import TokenFactory

ISSUER = "https://hub.test/api/core"
JWKS_URL = "http://core.test/.well-known/jwks.json"
DEFAULT_SCOPES = ("trading:read", "trading:execute", "trading:kill")


@dataclass(frozen=True, slots=True)
class TradingApi:
    client: AsyncClient
    engine: AsyncEngine
    tokens: TokenFactory
    auth: Callable[..., dict[str, str]]
    app: ASGIApp
    starter: FakeKillSwitchStarter
