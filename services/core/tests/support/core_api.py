"""Shared by the integration tests of the HTTP API."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from core_fakes import FakeNotifier, RecordingSignaler
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.manifest import MenuItem, ServiceManifest

REGISTRY_YAML = """
services:
  - {name: ghost, url: "http://ghost:8000", title: Ghost, icon: ghost, order: 50}
  - {name: core, url: "http://core:8000", title: Tổng quan, icon: dashboard, order: 0}
"""


class ManifestsByName:
    """A fetcher that knows `core` and nothing else, so no real network is needed."""

    async def fetch(self, url: str) -> ServiceManifest | None:
        if "core" not in url:
            return None
        menu = [MenuItem(label="Tổng quan", path="/hub/core")]
        return ServiceManifest(name="core", version="t", menu=menu)


ISSUER = "https://hub.test/api/core"
ORIGIN = "https://hub.test"
PASSWORD = "correct horse battery"
CLIENT_SECRET = "s3rvice-secret-that-is-at-least-32-characters"


@dataclass(frozen=True, slots=True)
class Api:
    client: AsyncClient
    engine: AsyncEngine
    add_user: Callable[..., Awaitable[None]]
    add_client: Callable[..., Awaitable[None]]
    notifier: FakeNotifier
    signaler: RecordingSignaler | None = None
