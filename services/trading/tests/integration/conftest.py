"""A migrated `trading` database on a real Postgres, and the app on top of it."""

from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from fake_starter import FakeKillSwitchStarter
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from testcontainers.core.container import DockerContainer
from trading_api import DEFAULT_SCOPES, ISSUER, JWKS_URL, TradingApi

from hub_common.auth import AuthSettings
from hub_common.db import DatabaseSettings, create_database_engine
from hub_common.testing.tokens import TokenFactory
from hub_tools.testing.postgres import PostgresStartError, start_postgres
from hub_tools.testing.service_db import migrated_service_database, service_database
from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.adapters.db.trades import SqlTradeJournal
from trading.bootstrap import create_app
from trading.settings import TradingSettings


@pytest.fixture(scope="session")
def postgres() -> Iterator[DockerContainer]:
    try:
        container = start_postgres()
    except PostgresStartError as error:
        pytest.fail(str(error))
    try:
        yield container
    finally:
        container.stop()


@pytest.fixture
def trading_database(postgres: DockerContainer) -> DatabaseSettings:
    """Settings that log in as `trading_svc` to the server above."""
    return service_database("trading", postgres)


MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"


@pytest.fixture
def migrated_database(postgres: DockerContainer) -> DatabaseSettings:
    """Schema at head. The container is shared, so tables are wiped per test."""
    return migrated_service_database("trading", postgres, MIGRATIONS_DIR)


@pytest.fixture
async def engine(migrated_database: DatabaseSettings) -> AsyncIterator[AsyncEngine]:
    engine = create_database_engine(migrated_database)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE trading.trade_events, trading.trades, trading.risk_days, "
                "trading.halt_state, trading.account_snapshot"
            )
        )
    yield engine
    await engine.dispose()


@pytest.fixture
def journal(engine: AsyncEngine) -> SqlTradeJournal:
    return SqlTradeJournal(engine)


@pytest.fixture
def risk_state(engine: AsyncEngine) -> SqlRiskStateStore:
    return SqlRiskStateStore(engine)


@pytest.fixture
def snapshots(engine: AsyncEngine) -> SqlSnapshotStore:
    return SqlSnapshotStore(engine)


@pytest.fixture
def starter() -> FakeKillSwitchStarter:
    return FakeKillSwitchStarter()


@pytest.fixture
async def api(
    engine: AsyncEngine, migrated_database: DatabaseSettings, starter: FakeKillSwitchStarter
) -> AsyncIterator[TradingApi]:
    tokens = TokenFactory(ISSUER)
    app = create_app(
        TradingSettings(),
        migrated_database,
        AuthSettings(jwks_url=JWKS_URL, issuer=ISSUER),
        tokens.key_source(),
        kill_switch_starter=starter,
    )

    def auth(*scopes: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {tokens.issue(scopes=scopes or DEFAULT_SCOPES)}"}

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield TradingApi(
            client=client, engine=engine, tokens=tokens, auth=auth, app=app, starter=starter
        )
    await app.state.engine.dispose()
