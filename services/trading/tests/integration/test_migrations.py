"""Alembic against a real Postgres."""

import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from hub_common.db import DatabaseSettings, create_database_engine

ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


def alembic_config(database: DatabaseSettings) -> Config:
    config = Config(str(ALEMBIC_INI))
    # Alembic's own `env.py` calls asyncio.run, so each command must run outside a running loop;
    # these tests are sync functions for that reason.
    config.attributes["database"] = database
    return config


async def version_rows(database: DatabaseSettings) -> list[tuple[str, str]]:
    engine = create_database_engine(database)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT table_schema, table_name FROM information_schema.tables "
                    "WHERE table_name = 'alembic_version'"
                )
            )
            return [(row[0], row[1]) for row in result]
    finally:
        await engine.dispose()


def test_migrations_upgrade_and_downgrade_cleanly(trading_database: DatabaseSettings) -> None:
    config = alembic_config(trading_database)

    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    assert asyncio.run(version_rows(trading_database)) == [("trading", "alembic_version")]


async def current_version(database: DatabaseSettings) -> str | None:
    engine = create_database_engine(database)
    try:
        async with engine.connect() as conn:
            return (
                await conn.execute(text("SELECT max(version_num) FROM trading.alembic_version"))
            ).scalar()
    finally:
        await engine.dispose()


def test_upgrade_is_committed(trading_database: DatabaseSettings) -> None:
    command.upgrade(alembic_config(trading_database), "head")

    assert asyncio.run(current_version(trading_database)) == "0003"


def test_upgrade_head_twice_is_a_no_op(trading_database: DatabaseSettings) -> None:
    config = alembic_config(trading_database)

    command.upgrade(config, "head")
    command.upgrade(config, "head")  # `make up` runs the migration job on every start


def schema_tables(database: DatabaseSettings) -> list[str]:
    async def read() -> list[str]:
        engine = create_database_engine(database)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = 'trading' ORDER BY table_name"
                    )
                )
                return [row[0] for row in result]
        finally:
            await engine.dispose()

    return asyncio.run(read())


def test_downgrade_to_base_removes_every_table(trading_database: DatabaseSettings) -> None:
    config = alembic_config(trading_database)
    command.upgrade(config, "head")

    command.downgrade(config, "base")

    assert schema_tables(trading_database) == ["alembic_version"]
    command.upgrade(config, "head")  # leave the shared database as other tests expect it


def test_each_revision_goes_down_one_step_and_up_again(trading_database: DatabaseSettings) -> None:
    config = alembic_config(trading_database)
    command.upgrade(config, "head")
    revisions = [r.revision for r in ScriptDirectory.from_config(config).walk_revisions()]

    for _ in revisions:
        command.downgrade(config, "-1")
        command.upgrade(config, "+1")
        command.downgrade(config, "-1")
    command.upgrade(config, "head")

    assert asyncio.run(current_version(trading_database)) == revisions[0]


def halt_rows(database: DatabaseSettings) -> list[tuple[int, bool]]:
    async def read() -> list[tuple[int, bool]]:
        engine = create_database_engine(database)
        try:
            async with engine.connect() as conn:
                result = await conn.execute(text("SELECT id, halted FROM trading.halt_state"))
                return [(row[0], row[1]) for row in result]
        finally:
            await engine.dispose()

    return asyncio.run(read())


def test_upgrade_seeds_the_halt_row_unhalted(trading_database: DatabaseSettings) -> None:
    command.upgrade(alembic_config(trading_database), "head")

    assert halt_rows(trading_database) == [(1, False)]


def test_seed_keeps_an_existing_halt(trading_database: DatabaseSettings) -> None:
    config = alembic_config(trading_database)
    command.upgrade(config, "0002")

    async def halt(value: str) -> None:
        engine = create_database_engine(trading_database)
        try:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        f"INSERT INTO trading.halt_state (id, halted) VALUES (1, {value}) "
                        f"ON CONFLICT (id) DO UPDATE SET halted = {value}"
                    )
                )
        finally:
            await engine.dispose()

    asyncio.run(halt("true"))
    command.upgrade(config, "head")

    assert halt_rows(trading_database) == [(1, True)]
    command.downgrade(config, "0002")
    command.upgrade(config, "head")  # downgrade keeps the row: a halt is data, not schema
    assert halt_rows(trading_database) == [(1, True)]
    asyncio.run(halt("false"))  # leave the shared database unhalted
