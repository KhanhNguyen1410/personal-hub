"""The two adapters under one contract: `FakeExchange`, and `PaperExchange` on a real Postgres."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from builders import limits
from contract_harness import ENTRY, SYMBOL, Harness
from fake_exchange import FakeExchange
from sqlalchemy import update
from trading_db import reset_trading_tables

from hub_common.db import DatabaseSettings, create_database_engine
from hub_tools.testing.service_db import migrated_service_database
from trading.adapters.db.paper import SqlPaperStore
from trading.adapters.db.tables import paper_account
from trading.application.paper import PaperExchange
from trading.domain.errors import ExchangeRejected
from trading.domain.market import Candle

REJECT_CODE = "110007"
MIGRATIONS_DIR = Path(__file__).parents[2] / "migrations"
START = datetime(2026, 12, 1, tzinfo=UTC)
STEP = timedelta(minutes=15)


def _market() -> tuple[FakeExchange, datetime]:
    candles = [
        Candle(
            symbol=SYMBOL,
            open_at=START + STEP * i,
            open=Decimal(100),
            high=Decimal(101),
            low=Decimal(99),
            close=Decimal(100),
            volume=Decimal(1),
        )
        for i in range(6)
    ]
    fake = FakeExchange()
    fake.seed_candles(SYMBOL, closed=candles[:5], open_candle=candles[5])
    fake.set_price(SYMBOL, Decimal("97450.5"))
    return fake, candles[5].open_at


@pytest.fixture(
    params=[
        pytest.param("fake"),
        pytest.param("paper", marks=pytest.mark.integration),
    ]
)
def database(request: pytest.FixtureRequest) -> DatabaseSettings | None:
    """None for the in-memory adapter. Sync, because Alembic runs its own event loop."""
    if request.param == "fake":
        return None
    postgres = request.getfixturevalue("postgres")
    return migrated_service_database("trading", postgres, MIGRATIONS_DIR)


@pytest.fixture
async def harness(database: DatabaseSettings | None) -> AsyncIterator[Harness]:
    market, forming_at = _market()
    if database is None:

        async def refuse() -> str:
            market.fail_next_place(with_=ExchangeRejected, code=REJECT_CODE)
            return REJECT_CODE

        yield Harness(
            exchange=market, entry=ENTRY, open_candle_at=forming_at, reject_next_order=refuse
        )
        return
    engine = create_database_engine(database)
    await reset_trading_tables(engine)
    store = SqlPaperStore(engine, starting_equity=Decimal(10000))

    async def empty_the_account() -> str:
        await store.account()
        async with engine.begin() as conn:
            await conn.execute(update(paper_account).values(cash=Decimal(1)))
        return REJECT_CODE

    yield Harness(
        exchange=PaperExchange(
            market=market, store=store, limits=limits(), clock=lambda: datetime.now(UTC)
        ),
        entry=ENTRY,
        open_candle_at=forming_at,
        reject_next_order=empty_the_account,
    )
    await engine.dispose()
