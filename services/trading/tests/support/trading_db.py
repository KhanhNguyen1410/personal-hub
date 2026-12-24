"""Wipe the `trading` tables between tests, leaving the rows migrations seed."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def reset_trading_tables(engine: AsyncEngine) -> None:
    """Empty every table, then put back the unhalted `halt_state` row of migration 0003."""
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "TRUNCATE trading.trade_events, trading.trades, trading.risk_days, "
                "trading.halt_state, trading.account_snapshot, trading.paper_account, "
                "trading.paper_leverage, trading.paper_orders, trading.paper_positions"
            )
        )
        await conn.execute(text("INSERT INTO trading.halt_state (id, halted) VALUES (1, false)"))
