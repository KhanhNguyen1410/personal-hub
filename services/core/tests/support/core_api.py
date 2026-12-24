"""Shared by the integration tests of the HTTP API."""

import base64
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import pyotp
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
MFA_KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
STEP_SECONDS = 30


@dataclass(frozen=True, slots=True)
class Authenticator:
    """The phone of an enrolled user, plus the recovery codes on paper."""

    secret: str
    recovery_codes: Sequence[str]

    def code(self, ahead: int = 0) -> str:
        """The code shown now, or `ahead` steps later.

        WATCH: only 0 and 1 are safe in tests. An earlier code may expire between here and the
        server when a 30-second step ends in between.
        """
        step = int(datetime.now(UTC).timestamp()) // STEP_SECONDS + ahead
        return pyotp.TOTP(self.secret).generate_otp(step)


@dataclass(frozen=True, slots=True)
class Api:
    client: AsyncClient
    engine: AsyncEngine
    add_user: Callable[..., Awaitable[None]]
    add_client: Callable[..., Awaitable[None]]
    enroll: Callable[..., Awaitable[Authenticator]]
    notifier: FakeNotifier
    signaler: RecordingSignaler | None = None
