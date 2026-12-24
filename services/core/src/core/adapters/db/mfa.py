"""`MfaRepository` on Postgres. The only place that sees both the sealed and the clear secret."""

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import ColumnElement, delete, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from core.adapters.db.tables import mfa_recovery_codes, user_mfa, users
from core.adapters.mfa_cipher import MfaCipher
from core.domain.mfa import Activation, MfaDevice, MfaSummary


class SqlMfaRepository:
    def __init__(self, engine: AsyncEngine, cipher: MfaCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def summary(self, user_id: uuid.UUID) -> MfaSummary | None:
        codes_left = (
            select(func.count())
            .select_from(mfa_recovery_codes)
            .where(mfa_recovery_codes.c.user_id == user_id, mfa_recovery_codes.c.used_at.is_(None))
            .scalar_subquery()
        )
        statement = select(user_mfa.c.confirmed_at, codes_left.label("codes_left")).where(
            user_mfa.c.user_id == user_id, user_mfa.c.confirmed_at.is_not(None)
        )
        async with self._engine.connect() as conn:
            row = (await conn.execute(statement)).mappings().first()
        if row is None:
            return None
        return MfaSummary(confirmed_at=row["confirmed_at"], recovery_codes_left=row["codes_left"])

    async def active(self, user_id: uuid.UUID) -> MfaDevice | None:
        return await self._device(user_id, user_mfa.c.confirmed_at.is_not(None))

    async def pending(self, user_id: uuid.UUID) -> MfaDevice | None:
        return await self._device(user_id, user_mfa.c.confirmed_at.is_(None))

    async def start(self, device: MfaDevice, *, proven_by: uuid.UUID | None) -> bool:
        statement = pg_insert(user_mfa).values(
            id=device.id,
            user_id=device.user_id,
            secret_sealed=self._cipher.seal(device.secret, user_id=device.user_id),
            created_at=device.created_at,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[user_mfa.c.user_id],
            index_where=user_mfa.c.confirmed_at.is_(None),
            set_={
                "id": statement.excluded.id,
                "secret_sealed": statement.excluded.secret_sealed,
                "created_at": statement.excluded.created_at,
            },
        )
        async with self._engine.begin() as conn:
            await _lock_user(conn, device.user_id)
            if await _confirmed_id(conn, device.user_id) != proven_by:
                return False
            await conn.execute(statement)
        return True

    async def cancel(self, user_id: uuid.UUID) -> None:
        async with self._engine.begin() as conn:
            await _lock_user(conn, user_id)
            await conn.execute(
                delete(user_mfa).where(
                    user_mfa.c.user_id == user_id, user_mfa.c.confirmed_at.is_(None)
                )
            )

    async def activate(self, device: MfaDevice, activation: Activation) -> bool:
        async with self._engine.begin() as conn:
            await _lock_user(conn, device.user_id)
            waiting = await conn.execute(
                select(user_mfa.c.id).where(
                    user_mfa.c.id == device.id, user_mfa.c.confirmed_at.is_(None)
                )
            )
            if waiting.first() is None:
                return False
            # The old device goes first: the unique index allows one confirmed row per user.
            await conn.execute(
                delete(user_mfa).where(
                    user_mfa.c.user_id == device.user_id, user_mfa.c.id != device.id
                )
            )
            await conn.execute(
                update(user_mfa)
                .where(user_mfa.c.id == device.id)
                .values(confirmed_at=activation.now, last_used_step=activation.step)
            )
            await _write_codes(conn, device.user_id, activation.code_hashes, activation.now)
            await _end_sessions(conn, device.user_id)
        return True

    async def consume_step(self, device_id: uuid.UUID, step: int) -> bool:
        # WATCH: một câu UPDATE có điều kiện. Hai request cùng mã: Postgres khoá dòng, request sau
        # đọc lại điều kiện, thấy nhịp đã dùng và nhận 0 dòng.
        statement = (
            update(user_mfa)
            .where(
                user_mfa.c.id == device_id,
                user_mfa.c.confirmed_at.is_not(None),
                or_(user_mfa.c.last_used_step.is_(None), user_mfa.c.last_used_step < step),
            )
            .values(last_used_step=step)
            .returning(user_mfa.c.id)
        )
        async with self._engine.begin() as conn:
            return (await conn.execute(statement)).first() is not None

    async def consume_recovery(
        self, user_id: uuid.UUID, code_hash: bytes, *, now: datetime
    ) -> bool:
        statement = (
            update(mfa_recovery_codes)
            .where(
                mfa_recovery_codes.c.user_id == user_id,
                mfa_recovery_codes.c.code_hash == code_hash,
                mfa_recovery_codes.c.used_at.is_(None),
            )
            .values(used_at=now)
            .returning(mfa_recovery_codes.c.user_id)
        )
        async with self._engine.begin() as conn:
            return (await conn.execute(statement)).first() is not None

    async def replace_recovery(
        self, proven_by: MfaDevice, code_hashes: Sequence[bytes], *, now: datetime
    ) -> bool:
        async with self._engine.begin() as conn:
            await _lock_user(conn, proven_by.user_id)
            if await _confirmed_id(conn, proven_by.user_id) != proven_by.id:
                return False
            await _write_codes(conn, proven_by.user_id, code_hashes, now)
        return True

    async def remove(self, user_id: uuid.UUID) -> bool:
        async with self._engine.begin() as conn:
            await _lock_user(conn, user_id)
            await conn.execute(
                delete(mfa_recovery_codes).where(mfa_recovery_codes.c.user_id == user_id)
            )
            removed = await conn.execute(
                delete(user_mfa)
                .where(user_mfa.c.user_id == user_id)
                .returning(user_mfa.c.confirmed_at)
            )
            confirmed = any(row.confirmed_at is not None for row in removed)
            if confirmed:
                await _end_sessions(conn, user_id)
        return confirmed

    async def _device(self, user_id: uuid.UUID, condition: ColumnElement[bool]) -> MfaDevice | None:
        statement = select(user_mfa).where(user_mfa.c.user_id == user_id, condition)
        async with self._engine.connect() as conn:
            row = (await conn.execute(statement)).mappings().first()
        if row is None:
            return None
        return MfaDevice(
            id=row["id"],
            user_id=user_id,
            secret=self._cipher.open(bytes(row["secret_sealed"]), user_id=user_id),
            created_at=row["created_at"],
        )


async def _lock_user(conn: AsyncConnection, user_id: uuid.UUID) -> None:
    # WATCH: MỌI hàm ghi `user_mfa` hoặc thay bộ mã phải gọi hàm này đầu tiên. Thiếu ở một chỗ là đủ
    # hỏng: `start` chen vào giữa `activate` thì thiết bị cũ bị xoá mà thiết bị mới không được xác
    # nhận, và user mất 2FA; hai lần "tạo lại mã" song song thì user có hai bộ mã.
    # JAVA≈: @Lock(PESSIMISTIC_WRITE) trên aggregate root.
    await conn.execute(select(users.c.id).where(users.c.id == user_id).with_for_update())


async def _confirmed_id(conn: AsyncConnection, user_id: uuid.UUID) -> uuid.UUID | None:
    """The confirmed device right now. Call after `_lock_user`, so that it cannot change."""
    statement = select(user_mfa.c.id).where(
        user_mfa.c.user_id == user_id, user_mfa.c.confirmed_at.is_not(None)
    )
    return (await conn.execute(statement)).scalar_one_or_none()


async def _write_codes(
    conn: AsyncConnection, user_id: uuid.UUID, code_hashes: Sequence[bytes], now: datetime
) -> None:
    await conn.execute(delete(mfa_recovery_codes).where(mfa_recovery_codes.c.user_id == user_id))
    if code_hashes:
        rows = [{"user_id": user_id, "code_hash": h, "created_at": now} for h in code_hashes]
        await conn.execute(insert(mfa_recovery_codes), rows)


async def _end_sessions(conn: AsyncConnection, user_id: uuid.UUID) -> None:
    # LEARN: tăng token_version là đủ: RefreshSession từ chối mọi refresh token của version cũ. Làm
    # trong cùng transaction để không có lúc nào thiết bị đã đổi mà phiên cũ còn sống.
    await conn.execute(
        update(users).where(users.c.id == user_id).values(token_version=users.c.token_version + 1)
    )
