"""Build the `core` app on a test database, for the integration tests."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyotp
from core_api import (
    CLIENT_SECRET,
    ISSUER,
    MFA_KEY,
    ORIGIN,
    PASSWORD,
    REGISTRY_YAML,
    STEP_SECONDS,
    Api,
    Authenticator,
    ManifestsByName,
)
from core_fakes import FakeNotifier, RecordingSignaler
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.cli import NewClient, NewUser, create_client, create_user
from core.adapters.db.mfa import SqlMfaRepository
from core.adapters.db.users import SqlUserRepository
from core.adapters.keys.keyring import rotate
from core.adapters.mfa_cipher import MfaCipher
from core.adapters.passwords import Argon2Passwords
from core.application.ports import ApprovalSignaler
from core.bootstrap import create_app
from core.domain.mfa import Activation, MfaDevice, hash_recovery_code, new_recovery_codes
from core.settings import CoreSettings
from hub_common.db import DatabaseSettings


async def enroll(engine: AsyncEngine, username: str = "khanh") -> Authenticator:
    """Give the user a confirmed device, as `enroll-mfa` does, without using up a current code."""
    user = await SqlUserRepository(engine).get_by_username(username)
    assert user is not None
    now = datetime.now(UTC)
    phone = Authenticator(pyotp.random_base32(), new_recovery_codes())
    devices = SqlMfaRepository(engine, MfaCipher(MFA_KEY))
    device = MfaDevice(id=uuid.uuid4(), user_id=user.id, secret=phone.secret, created_at=now)
    assert await devices.start(device, proven_by=None)
    activation = Activation(
        step=int(now.timestamp()) // STEP_SECONDS - 1,
        code_hashes=[hash_recovery_code(code) for code in phone.recovery_codes],
        now=now,
    )
    assert await devices.activate(device, activation)
    return phone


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
    values: dict[str, Any] = {
        "public_origin": ORIGIN,
        "issuer": ISSUER,
        "keys_dir": tmp_path,
        "registry_file": registry_file,
        "mfa_required": False,  # like dev and CI; the 2FA tests switch it on
        "mfa_key": MFA_KEY,
    }
    core_settings = CoreSettings(**(values | settings))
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

    async def enroll_user(username: str = "khanh") -> Authenticator:
        return await enroll(engine, username)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as client:
        yield Api(
            client=client,
            engine=engine,
            add_user=add_user,
            add_client=add_client,
            enroll=enroll_user,
            notifier=notifier,
            signaler=recorder,
        )
    await app.state.engine.dispose()
