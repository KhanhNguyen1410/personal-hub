"""`SqlMfaRepository` against a real Postgres: what must be atomic, and what must not leak."""

import asyncio
import base64
import uuid
from datetime import UTC, datetime

import pytest
from core_api import MFA_KEY, Api
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.db.mfa import SqlMfaRepository
from core.adapters.db.users import SqlUserRepository
from core.adapters.mfa_cipher import MfaCipher
from core.domain.errors import MfaUnavailable
from core.domain.mfa import Activation, MfaDevice

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
OTHER_KEY = base64.urlsafe_b64encode(bytes(32)).decode()
LOCK_WAIT_SECONDS = 0.5  # long enough for a statement that does not wait for the lock


@pytest.fixture
def devices(engine: AsyncEngine) -> SqlMfaRepository:
    return SqlMfaRepository(engine, MfaCipher(MFA_KEY))


@pytest.fixture
async def user_id(api: Api) -> uuid.UUID:
    await api.add_user()
    user = await SqlUserRepository(api.engine).get_by_username("khanh")
    assert user is not None
    return user.id


async def enrolled(
    devices: SqlMfaRepository, user_id: uuid.UUID, *hashes: bytes, secret: str = "SECRET"
) -> MfaDevice:
    """A confirmed device whose last used step is 10."""
    mine = device(user_id, secret)
    assert await devices.start(mine, proven_by=None)
    assert await devices.activate(mine, activation(10, *hashes))
    return mine


def device(user_id: uuid.UUID, secret: str = "SECRET") -> MfaDevice:
    return MfaDevice(id=uuid.uuid4(), user_id=user_id, secret=secret, created_at=NOW)


def activation(step: int = 10, *hashes: bytes) -> Activation:
    return Activation(step=step, code_hashes=hashes, now=NOW)


async def scalar(engine: AsyncEngine, sql: str) -> object:
    async with engine.connect() as conn:
        return (await conn.execute(text(sql))).scalar()


async def test_secret_is_not_stored_in_clear(
    devices: SqlMfaRepository, user_id: uuid.UUID, engine: AsyncEngine
) -> None:
    new = device(user_id, "PLAINSECRET")
    await devices.start(new, proven_by=None)

    stored = await scalar(engine, "SELECT secret_sealed FROM core.user_mfa")

    assert isinstance(stored, bytes)
    assert b"PLAINSECRET" not in stored
    assert await devices.pending(user_id) == new


async def test_pending_device_is_not_active(devices: SqlMfaRepository, user_id: uuid.UUID) -> None:
    await devices.start(device(user_id), proven_by=None)

    assert await devices.active(user_id) is None
    assert await devices.summary(user_id) is None


async def test_second_setup_replaces_the_first(
    devices: SqlMfaRepository, user_id: uuid.UUID
) -> None:
    first, second = device(user_id), device(user_id)
    await devices.start(first, proven_by=None)
    await devices.start(second, proven_by=None)

    assert await devices.pending(user_id) == second
    assert await devices.activate(first, activation()) is False


async def test_activating_replaces_device_and_codes_and_ends_sessions(
    devices: SqlMfaRepository, user_id: uuid.UUID, engine: AsyncEngine
) -> None:
    old = await enrolled(devices, user_id, b"old-code", secret="OLD")
    new = device(user_id, "NEW")
    await devices.start(new, proven_by=old.id)
    version = await scalar(engine, "SELECT token_version FROM core.users")

    assert await devices.activate(new, activation(11, b"new-1", b"new-2")) is True

    assert await devices.active(user_id) == new
    assert await devices.pending(user_id) is None
    summary = await devices.summary(user_id)
    assert summary is not None
    assert (summary.confirmed_at, summary.recovery_codes_left) == (NOW, 2)
    assert await devices.consume_recovery(user_id, b"old-code", now=NOW) is False
    assert version is not None
    assert await scalar(engine, "SELECT token_version FROM core.users") == version + 1  # type: ignore[operator]


async def test_step_only_moves_forward(devices: SqlMfaRepository, user_id: uuid.UUID) -> None:
    mine = await enrolled(devices, user_id)

    used = [await devices.consume_step(mine.id, step) for step in (10, 11, 11, 9, 12)]

    assert used == [False, True, False, False, True]


async def test_step_of_a_pending_device_cannot_be_used(
    devices: SqlMfaRepository, user_id: uuid.UUID
) -> None:
    mine = device(user_id)
    await devices.start(mine, proven_by=None)

    assert await devices.consume_step(mine.id, 10) is False


async def test_parallel_use_of_one_step_or_one_code_has_one_winner(
    devices: SqlMfaRepository, user_id: uuid.UUID
) -> None:
    mine = await enrolled(devices, user_id, b"code")

    steps = await asyncio.gather(*(devices.consume_step(mine.id, 11) for _ in range(5)))
    codes = await asyncio.gather(
        *(devices.consume_recovery(user_id, b"code", now=NOW) for _ in range(5))
    )

    assert (steps.count(True), codes.count(True)) == (1, 1)


async def test_parallel_renewals_leave_one_set_of_codes(
    devices: SqlMfaRepository, user_id: uuid.UUID
) -> None:
    mine = await enrolled(devices, user_id)

    await asyncio.gather(
        *(
            devices.replace_recovery(mine, [f"{n}-{i}".encode() for i in range(3)], now=NOW)
            for n in range(4)
        )
    )

    summary = await devices.summary(user_id)
    assert summary is not None
    assert summary.recovery_codes_left == 3


async def test_remove_deletes_everything_once(
    devices: SqlMfaRepository, user_id: uuid.UUID, engine: AsyncEngine
) -> None:
    await enrolled(devices, user_id, b"code")

    assert await devices.remove(user_id) is True
    assert await devices.remove(user_id) is False

    assert await scalar(engine, "SELECT count(*) FROM core.mfa_recovery_codes") == 0
    assert await devices.active(user_id) is None


@pytest.mark.parametrize("key", [None, OTHER_KEY], ids=["missing", "wrong"])
async def test_unreadable_secret_fails_instead_of_looking_unenrolled(
    devices: SqlMfaRepository, user_id: uuid.UUID, engine: AsyncEngine, key: str | None
) -> None:
    await enrolled(devices, user_id)

    with pytest.raises(MfaUnavailable):
        await SqlMfaRepository(engine, MfaCipher(key)).active(user_id)


async def test_setup_and_activation_wait_for_each_other(
    devices: SqlMfaRepository, user_id: uuid.UUID, engine: AsyncEngine
) -> None:
    # A second tab starts a setup while the first one confirms. Unless both take the user's row
    # lock, the first deletes the old device and then finds its own pending row overwritten: the
    # user ends up with no device at all, and is told that it worked.
    old = await enrolled(devices, user_id)
    first, second = device(user_id), device(user_id)
    await devices.start(first, proven_by=old.id)

    async with engine.begin() as conn:
        await conn.execute(text("SELECT id FROM core.users FOR UPDATE"))
        confirming = asyncio.create_task(devices.activate(first, activation(11)))
        starting = asyncio.create_task(devices.start(second, proven_by=old.id))
        finished, _ = await asyncio.wait({confirming, starting}, timeout=LOCK_WAIT_SECONDS)
        assert finished == set()
    await asyncio.gather(confirming, starting)

    survivor = await devices.active(user_id)
    assert survivor == (first if confirming.result() else old)


async def test_setup_proven_by_a_device_that_is_gone_is_refused(
    devices: SqlMfaRepository, user_id: uuid.UUID
) -> None:
    # `reset-mfa` ran between the proof and the write: the web must not enrol a first device.
    old = await enrolled(devices, user_id)
    await devices.remove(user_id)

    assert await devices.start(device(user_id), proven_by=old.id) is False
    assert await devices.pending(user_id) is None


async def test_first_setup_is_refused_once_a_device_exists(
    devices: SqlMfaRepository, user_id: uuid.UUID
) -> None:
    await enrolled(devices, user_id)

    assert await devices.start(device(user_id), proven_by=None) is False


async def test_codes_proven_by_a_replaced_device_are_refused(
    devices: SqlMfaRepository, user_id: uuid.UUID
) -> None:
    old = await enrolled(devices, user_id)
    new = device(user_id)
    await devices.start(new, proven_by=old.id)
    await devices.activate(new, activation(11, b"new-code"))

    assert await devices.replace_recovery(old, [b"stale"], now=NOW) is False
    assert await devices.consume_recovery(user_id, b"new-code", now=NOW) is True


async def test_cancelled_setup_cannot_be_confirmed(
    devices: SqlMfaRepository, user_id: uuid.UUID
) -> None:
    mine = device(user_id)
    await devices.start(mine, proven_by=None)

    await devices.cancel(user_id)

    assert await devices.activate(mine, activation()) is False
