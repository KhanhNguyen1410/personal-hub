"""Shared by the integration tests of the HTTP API."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from core_fakes import FakeNotifier
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

ISSUER = "https://hub.test/api/core"
ORIGIN = "https://hub.test"
PASSWORD = "correct horse battery"


@dataclass(frozen=True, slots=True)
class Api:
    client: AsyncClient
    engine: AsyncEngine
    add_user: Callable[..., Awaitable[None]]
    notifier: FakeNotifier
