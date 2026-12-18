"""Repositories and the `create-user` operation against a real Postgres."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from core.adapters.cli import NewUser, create_user
from core.adapters.db.audit import SqlAuditLog
from core.adapters.db.refresh_tokens import SqlRefreshTokenRepository
from core.adapters.db.users import SqlUserRepository
from core.adapters.passwords import Argon2Passwords
from core.domain.users import RefreshRecord

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)


async def test_create_user_cli_is_idempotent(engine: AsyncEngine) -> None:
    passwords = Argon2Passwords()
    users = SqlUserRepository(engine)

    await create_user(
        engine, NewUser(username="khanh", password="one", scopes=("hub:read",)), passwords
    )
    first = await users.get_by_username("khanh")
    two = NewUser(username="khanh", password="two", scopes=("hub:read", "hub:admin"))
    await create_user(engine, two, passwords)
    second = await users.get_by_username("khanh")

    assert first is not None
    assert second is not None
    assert second.id == first.id  # same row, updated
    assert second.token_version == first.token_version + 1  # old sessions die
    assert second.scopes == {"hub:read", "hub:admin"}
    assert await passwords.verify(second.password_hash, "two")
    assert not await passwords.verify(second.password_hash, "one")


async def test_user_is_found_by_username_and_by_id(engine: AsyncEngine) -> None:
    await create_user(
        engine, NewUser(username="khanh", password="x", scopes=("a", "b")), Argon2Passwords()
    )
    users = SqlUserRepository(engine)

    by_name = await users.get_by_username("khanh")

    assert by_name is not None
    assert by_name.scopes == {"a", "b"}
    assert by_name.token_version == 0
    assert await users.get(by_name.id) == by_name
    assert await users.get_by_username("nobody") is None
    assert await users.get(uuid.uuid4()) is None


async def test_update_password_hash_changes_only_the_hash(engine: AsyncEngine) -> None:
    plain = NewUser(username="khanh", password="x", scopes=())
    await create_user(engine, plain, Argon2Passwords())
    users = SqlUserRepository(engine)
    before = await users.get_by_username("khanh")
    assert before is not None

    await users.update_password_hash(before.id, "new-hash")

    after = await users.get(before.id)
    assert after is not None
    assert after.password_hash == "new-hash"
    assert after.username == before.username


async def test_refresh_token_is_stored_by_hash_only(engine: AsyncEngine) -> None:
    plain = NewUser(username="khanh", password="x", scopes=())
    await create_user(engine, plain, Argon2Passwords())
    user = await SqlUserRepository(engine).get_by_username("khanh")
    assert user is not None
    record = RefreshRecord(
        id=uuid.uuid4(),
        family_id=uuid.uuid4(),
        user_id=user.id,
        token_hash=b"\x01" * 32,
        token_version=0,
        expires_at=NOW + timedelta(days=7),
        created_at=NOW,
    )

    await SqlRefreshTokenRepository(engine).add(record)

    async with engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT token_hash, family_id, used_at, revoked_at FROM core.refresh_tokens")
            )
        ).one()
    assert bytes(row[0]) == record.token_hash
    assert row[1] == record.family_id
    assert row[2] is None
    assert row[3] is None


async def test_audit_entry_keeps_details_and_tolerates_a_bad_ip(engine: AsyncEngine) -> None:
    audit = SqlAuditLog(engine, lambda: NOW)

    await audit.record("login_failed", actor="khanh", ip="203.0.113.7", details={"reason": "x"})
    await audit.record("login_failed", actor="khanh", ip="not-an-ip")

    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                text("SELECT host(ip), details->>'reason' FROM core.audit_log ORDER BY id")
            )
        ).all()
    assert [tuple(row) for row in rows] == [("203.0.113.7", "x"), (None, None)]
