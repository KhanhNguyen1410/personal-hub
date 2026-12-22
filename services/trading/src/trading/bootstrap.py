"""Composition root: the only place that builds concrete objects and wires them together."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import httpx
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from hub_common.auth import AuthSettings, JWKSClient, KeySource, install_auth
from hub_common.db import DatabaseSettings, create_database_engine, database_check
from hub_common.log import configure_logging
from hub_common.web import RequestIdMiddleware, install_problem_handlers
from hub_common.web.health import health_router
from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.adapters.db.trades import SqlTradeJournal, SqlTradeReader
from trading.adapters.http.account import build_account_router
from trading.adapters.http.kill_switch import build_kill_switch_router
from trading.adapters.http.manifest import build_manifest_router
from trading.adapters.http.problems import PROBLEMS
from trading.adapters.http.status import build_status_router
from trading.adapters.http.trades import build_trades_router
from trading.adapters.temporal.activities import TradeActivities
from trading.adapters.temporal.starter import UnavailableKillSwitchStarter
from trading.application.kill_switch import ActivateKillSwitch, ReleaseKillSwitch
from trading.application.ports import Exchange, KillSwitchStarter
from trading.application.queries import GetAccount
from trading.application.trade import (
    Clock,
    CloseNow,
    PlaceEntry,
    PrepareTrade,
    RecheckAndSize,
    ReconcileOrder,
    RecordOutcome,
    ResolveLostEntry,
    RiskSources,
    SetLeverage,
    TradeUseCases,
    VerifyStopLoss,
)
from trading.domain.risk import RiskLimits
from trading.settings import TradingSettings


def risk_limits(settings: TradingSettings) -> RiskLimits:
    """The §4.1 limits and the cost rates, as the domain wants them."""
    return RiskLimits(
        risk_per_trade=settings.risk_per_trade,
        max_daily_loss=settings.max_daily_loss,
        max_margin_fraction=settings.max_margin_fraction,
        max_trades_per_day=settings.max_trades_per_day,
        max_leverage=settings.max_leverage,
        taker_fee=settings.taker_fee,
        slippage=settings.backtest_slippage,
    )


def _now() -> datetime:
    return datetime.now(UTC)


def trade_activities(
    *, exchange: Exchange, engine: AsyncEngine, settings: TradingSettings, clock: Clock = _now
) -> TradeActivities:
    """The trade activities on a real journal; the worker (Task 8) registers them."""
    journal = SqlTradeJournal(engine)
    sources = RiskSources(market=exchange, account=exchange, risk_state=SqlRiskStateStore(engine))
    limits = risk_limits(settings)
    return TradeActivities(
        TradeUseCases(
            prepare=PrepareTrade(sources=sources, journal=journal, limits=limits, clock=clock),
            recheck=RecheckAndSize(
                sources=sources,
                journal=journal,
                limits=limits,
                max_drift=settings.max_price_drift,
                clock=clock,
            ),
            set_leverage=SetLeverage(orders=exchange),
            place=PlaceEntry(orders=exchange, journal=journal, clock=clock),
            reconcile=ReconcileOrder(orders=exchange),
            verify=VerifyStopLoss(account=exchange),
            close=CloseNow(orders=exchange),
            record=RecordOutcome(journal=journal, clock=clock),
            resolve_lost=ResolveLostEntry(journal=journal, clock=clock),
        )
    )


def create_app(  # noqa: PLR0913 - one wiring point; the first four mirror `learning`
    settings: TradingSettings | None = None,
    database: DatabaseSettings | None = None,
    auth: AuthSettings | None = None,
    keys: KeySource | None = None,
    *,
    kill_switch_starter: KillSwitchStarter | None = None,
) -> FastAPI:
    """Build the FastAPI app; uvicorn calls this with `--factory`.

    Args:
        settings: Service settings; read from `HUB_TRADING_*` when omitted.
        database: Database settings; read from `HUB_DB_*` when omitted.
        auth: Where to find the token issuer and its JWKS; read from `HUB_AUTH_*` when omitted.
        keys: Signing-key source; a `JWKSClient` on `auth.jwks_url` when omitted.
        kill_switch_starter: Starts the kill-switch workflow; one that always reports "not
            started" until Task 8 when omitted (the halt is still written).

    Returns:
        The app. Its engine is in `app.state.engine` and is disposed on shutdown.
    """
    settings = settings or TradingSettings()
    database = database or DatabaseSettings()
    auth = auth or AuthSettings()
    configure_logging(level=settings.log_level)
    engine = create_database_engine(database)
    # LEARN: JWKSClient chỉ gọi core khi cần khoá, nên core chết thì trading vẫn phục vụ
    # nhờ khoá đã cache.
    http_client = httpx.AsyncClient()
    key_source = keys or JWKSClient(http_client, auth.jwks_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await http_client.aclose()
        await engine.dispose()

    app = FastAPI(lifespan=lifespan, title="hub trading")
    app.state.engine = engine
    app.add_middleware(RequestIdMiddleware)
    install_problem_handlers(app, PROBLEMS)
    install_auth(app, keys=key_source, issuer=auth.issuer)
    app.include_router(
        health_router(
            checks={"database": database_check(engine)},
            timeout_seconds=settings.readiness_timeout_seconds,
        )
    )
    app.include_router(build_manifest_router())
    app.include_router(build_status_router(settings.okx_environment))
    journal = SqlTradeJournal(engine)
    risk_state = SqlRiskStateStore(engine)
    snapshots = SqlSnapshotStore(engine)
    starter = kill_switch_starter or UnavailableKillSwitchStarter()
    app.include_router(build_trades_router(SqlTradeReader(engine)))
    app.include_router(
        build_account_router(
            GetAccount(
                snapshots=snapshots,
                risk_state=risk_state,
                journal=journal,
                limits=risk_limits(settings),
                clock=_now,
            ),
            settings.okx_environment,
        )
    )
    app.include_router(
        build_kill_switch_router(
            ActivateKillSwitch(risk_state=risk_state, starter=starter, clock=_now),
            ReleaseKillSwitch(risk_state=risk_state, clock=_now),
        )
    )
    return app
