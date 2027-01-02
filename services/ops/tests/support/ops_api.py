"""Shared by the tests of the HTTP API."""

from collections.abc import Callable
from dataclasses import dataclass

from httpx import AsyncClient

ISSUER = "https://hub.test/api/core"
JWKS_URL = "http://core.test/.well-known/jwks.json"
DEFAULT_SCOPES = ("ops:read",)


@dataclass(frozen=True, slots=True, kw_only=True)
class OpsApi:
    client: AsyncClient
    auth: Callable[..., dict[str, str]]
