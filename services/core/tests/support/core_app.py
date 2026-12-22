"""Build the `core` app on a test database, for the integration tests."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from core_api import CLIENT_SECRET, ISSUER, ORIGIN, PASSWORD, REGISTRY_YAML, Api, ManifestsByName
from core_fakes import FakeNotifier, RecordingSignaler
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.cli import NewClient, NewUser, create_client, create_user
from core.adapters.keys.keyring import rotate
from core.adapters.passwords import Argon2Passwords
from core.application.ports import ApprovalSignaler
from core.bootstrap import create_app
from core.settings import CoreSettings
from hub_common.db import DatabaseSettings


@asynccontextmanager
async def build_api(
    engine: AsyncEngine,
    database: DatabaseSettings,
    tmp_path: Path,
    *,
    signaler: ApprovalSignaler | None = None,
    **settings: Any,
) -> AsyncIterator[Api]:
    """An app on the test database; `settings` override CoreSettings fields.

    Without `signaler`, wake-ups are recorded in `Api.signaler` instead of reaching Temporal.
    """
    rotate(tmp_path)
    registry_file = tmp_path / "registry.yaml"
    registry_file.write_text(REGISTRY_YAML, encoding="utf-8")
    core_settings = CoreSettings(
        public_origin=ORIGIN,
        issuer=ISSUER,
        keys_dir=tmp_path,
        registry_file=registry_file,
        **settings,
    )
    notifier = FakeNotifier()
    recorder = RecordingSignaler() if signaler is None else None
    app = create_app(
        core_settings, database, notifier, ManifestsByName(), signaler=signaler or recorder
    )
    passwords = Argon2Passwords()

    async def add_user(username: str = "khanh", scopes: tuple[str, ...] = ("hub:read",)) -> None:
        await create_user(
            engine, NewUser(username=username, password=PASSWORD, scopes=scopes), passwords
        )

    async def add_client(client_id: str, scopes: tuple[str, ...]) -> None:
        new = NewClient(client_id=client_id, secret=CLIENT_SECRET, scopes=scopes)
        await create_client(engine, new, passwords)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        yield Api(
            client=client,
            engine=engine,
            add_user=add_user,
            add_client=add_client,
            notifier=notifier,
            signaler=recorder,
        )
    await app.state.engine.dispose()
