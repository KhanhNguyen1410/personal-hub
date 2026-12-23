"""Composition root: the only place that builds concrete objects and wires them together."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, Final

import httpx
from fastapi import FastAPI
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine
from temporalio.client import Client

from hub_common.auth import (
    AuthSettings,
    JWKSClient,
    KeySource,
    ServiceClientSettings,
    ServiceTokenAuth,
    ServiceTokenProvider,
    install_auth,
)
from hub_common.db import DatabaseSettings, create_database_engine, database_check
from hub_common.log import configure_logging
from hub_common.observe import observe_app, observe_process
from hub_common.otel import ObservabilitySettings, instrument_engine
from hub_common.temporal import TemporalSettings, TemporalUnavailable, connect
from hub_common.temporal.approval import ApprovalActivities
from hub_common.temporal.retry import OUTAGE_BUDGET
from hub_common.web import RequestIdMiddleware, install_problem_handlers
from hub_common.web.health import health_router
from hub_common.web.http_client import internal_client
from trading.adapters.bybit.market_data import PublicMarketData
from trading.adapters.db.paper import SqlPaperStore
from trading.adapters.db.risk_state import SqlRiskStateStore
from trading.adapters.db.snapshots import SqlSnapshotStore
from trading.adapters.db.trades import SqlTradeJournal, SqlTradeReader
from trading.adapters.http.account import build_account_router
from trading.adapters.http.candles import build_candles_router
from trading.adapters.http.kill_switch import build_kill_switch_router
from trading.adapters.http.manifest import build_manifest_router
from trading.adapters.http.problems import PROBLEMS
from trading.adapters.http.status import build_status_router
from trading.adapters.http.trades import build_trades_router
from trading.adapters.temporal.activities import TradeActivities
from trading.adapters.temporal.ops_activities import (
    KillSwitchActivities,
    ScanActivities,
    SyncActivities,
)
from trading.adapters.temporal.starter import TemporalKillSwitchStarter
from trading.application.candles import GetCandles
from trading.application.kill_switch import (
    ActivateKillSwitch,
    CancelAllOrders,
    CloseForKill,
    KillSwitchUseCases,
    ReleaseKillSwitch,
    ScanKillState,
    SettleKilledTrades,
)
from trading.application.paper import PaperExchange, check_prices
from trading.application.ports import (
    AccountExchange,
    Exchange,
    KillSwitchStarter,
    RiskContextReader,
    TradeJournal,
)
from trading.application.queries import GetAccount
from trading.application.scan import ScanMarket
from trading.application.sync import SyncAccount
from trading.application.trade import (
    Clock,
    CloseNow,
    PlaceEntry,
    PrepareTrade,
    ReadKillSwitch,
    RecheckAndSize,
    ReconcileOrder,
    RecordOutcome,
    ResolveLostEntry,
    RiskSources,
    SetLeverage,
    TradeUseCases,
    VerifyStopLoss,
)
from trading.domain.paper import ENVIRONMENT
from trading.domain.risk import RiskLimits
from trading.domain.strategies import STRATEGIES
from trading.settings import TradingSettings


def risk_limits(settings: TradingSettings) -> RiskLimits:
    """The §4.1 limits and the cost rates, as the domain wants them."""
    return settings.risk_limits()


# request_approval's calls to core (create, read, expire), each allowed OUTAGE_BUDGET.
APPROVAL_STEPS: Final = 3
APPROVAL_SWEEP_MARGIN: Final = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(UTC)


# httpx logs every request at INFO (method, URL with its query), several times a minute. Failures
# still reach the log through our own exceptions.
HTTP_LOG_LEVEL: Final = logging.WARNING


def quiet_http_logs() -> None:
    logging.getLogger("httpx").setLevel(HTTP_LOG_LEVEL)


def market_client(settings: TradingSettings) -> httpx.AsyncClient:
    """The one way out to the exchange: public prices, no key, no request id, no trace header."""
    return httpx.AsyncClient(
        base_url=settings.market_base_url, timeout=settings.request_timeout_seconds
    )


def paper_exchange(
    *,
    http: httpx.AsyncClient,
    engine: AsyncEngine,
    settings: TradingSettings,
    clock: Clock = _now,
) -> PaperExchange:
    return PaperExchange(
        market=PublicMarketData(http, now=clock),
        store=SqlPaperStore(engine, starting_equity=settings.starting_equity),
        limits=risk_limits(settings),
        clock=clock,
    )


def build_trade_activities(  # noqa: PLR0913 - one wiring point; all keyword-only
    *,
    exchange: Exchange,
    journal: TradeJournal,
    risk_state: RiskContextReader,
    settings: TradingSettings,
    clock: Clock = _now,
) -> TradeActivities:
    """The trade activities on the given journal and risk state (SQL in production)."""
    sources = RiskSources(market=exchange, account=exchange, risk_state=risk_state)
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
            kill_switch=ReadKillSwitch(risk_state=risk_state),
        )
    )


def trade_activities(
    *, exchange: Exchange, engine: AsyncEngine, settings: TradingSettings, clock: Clock = _now
) -> TradeActivities:
    return build_trade_activities(
        exchange=exchange,
        journal=SqlTradeJournal(engine),
        risk_state=SqlRiskStateStore(engine),
        settings=settings,
        clock=clock,
    )


def scan_activities(*, exchange: Exchange, settings: TradingSettings) -> ScanActivities:
    scan = ScanMarket(market=exchange, symbols=settings.symbols, strategies=STRATEGIES)
    return ScanActivities(scan)


def approval_orphan_after(settings: TradingSettings) -> timedelta:
    """How long `awaiting_approval` may last while its TradeWorkflow could still be alive."""
    # WATCH: request_approval có 3 bước tới core (tạo, đọc, hết hạn), mỗi bước chịu outage tới
    # OUTAGE_BUDGET; cộng TTL duyệt và một khoảng cho kiểm lại. Ngắn hơn thì sync có thể huỷ lệnh
    # của workflow đang sống (vẫn không gửi gì, nhưng mất lệnh người đã duyệt).
    ttl = timedelta(seconds=settings.approval_ttl_seconds)
    return ttl + APPROVAL_STEPS * OUTAGE_BUDGET + APPROVAL_SWEEP_MARGIN


def sync_activities(  # noqa: PLR0913 - keyword-only wiring of one use case
    *,
    exchange: Exchange,
    engine: AsyncEngine,
    starter: KillSwitchStarter,
    settings: TradingSettings,
    clock: Clock = _now,
) -> SyncActivities:
    return SyncActivities(
        SyncAccount(
            exchange=exchange,
            journal=SqlTradeJournal(engine),
            snapshots=SqlSnapshotStore(engine),
            risk_state=SqlRiskStateStore(engine),
            starter=starter,
            clock=clock,
            approval_orphan_after=approval_orphan_after(settings),
        )
    )


def build_kill_switch_activities(
    *, exchange: AccountExchange, journal: TradeJournal, clock: Clock = _now
) -> KillSwitchActivities:
    return KillSwitchActivities(
        KillSwitchUseCases(
            cancel=CancelAllOrders(orders=exchange),
            scan=ScanKillState(exchange=exchange, journal=journal),
            close=CloseForKill(orders=exchange),
            reconcile=ReconcileOrder(orders=exchange),
            settle=SettleKilledTrades(orders=exchange, journal=journal, clock=clock),
        )
    )


@dataclass(frozen=True, slots=True)
class WorkerDependencies:
    """What `trading.worker` registers, and the check it runs before it polls."""

    activities: list[Callable[..., Any]]
    preflight: Callable[[], Awaitable[None]]


@asynccontextmanager
async def build_worker_dependencies(
    settings: TradingSettings,
    database: DatabaseSettings,
    service_client: ServiceClientSettings,
) -> AsyncIterator[WorkerDependencies]:
    """The activities of the `trading` worker, open for as long as the block runs.

    It trades on the paper account (ADR-019) and reaches core with its own service token
    (`trading-worker`).
    """
    engine = create_database_engine(database)
    instrument_engine(engine)
    timeout = settings.request_timeout_seconds
    token_http = internal_client(timeout=timeout)
    core = internal_client(
        base_url=settings.core_url,
        auth=ServiceTokenAuth(ServiceTokenProvider(token_http, service_client)),
        timeout=timeout,
    )
    prices = market_client(settings)
    exchange = paper_exchange(http=prices, engine=engine, settings=settings)
    approvals = ApprovalActivities(core)
    journal = SqlTradeJournal(engine)
    starter = TemporalKillSwitchStarter(_temporal_client_factory())
    try:
        yield WorkerDependencies(
            activities=[
                *trade_activities(exchange=exchange, engine=engine, settings=settings).all(),
                *scan_activities(exchange=exchange, settings=settings).all(),
                *sync_activities(
                    exchange=exchange, engine=engine, starter=starter, settings=settings
                ).all(),
                *build_kill_switch_activities(exchange=exchange, journal=journal).all(),
                approvals.create_approval,
                approvals.read_approval,
                approvals.expire_approval,
                approvals.send_notification,
            ],
            preflight=partial(check_prices, exchange, settings.symbols),
        )
    finally:
        await prices.aclose()
        await core.aclose()
        await token_http.aclose()
        await engine.dispose()


def _temporal_client_factory() -> Callable[[], Awaitable[Client]]:
    async def connect_lazily() -> Client:
        try:
            return await connect(TemporalSettings())
        except ValidationError as err:
            # No HUB_TEMPORAL_* (profile without the engine): the same "cannot reach it" answer.
            message = "Temporal is not configured"
            raise TemporalUnavailable(message) from err

    return connect_lazily


def _include_trading_routers(
    app: FastAPI,
    settings: TradingSettings,
    *,
    prices: httpx.AsyncClient,
    starter: KillSwitchStarter,
) -> None:
    engine: AsyncEngine = app.state.engine
    app.include_router(build_manifest_router())
    app.include_router(build_status_router(ENVIRONMENT))
    journal = SqlTradeJournal(engine)
    risk_state = SqlRiskStateStore(engine)
    snapshots = SqlSnapshotStore(engine)
    app.include_router(build_trades_router(SqlTradeReader(engine)))
    app.include_router(
        build_candles_router(
            GetCandles(market=PublicMarketData(prices, now=_now), symbols=settings.symbols)
        )
    )
    app.include_router(
        build_account_router(
            GetAccount(
                snapshots=snapshots,
                risk_state=risk_state,
                journal=journal,
                limits=risk_limits(settings),
                clock=_now,
            ),
            ENVIRONMENT,
        )
    )
    app.include_router(
        build_kill_switch_router(
            ActivateKillSwitch(risk_state=risk_state, starter=starter, clock=_now),
            ReleaseKillSwitch(risk_state=risk_state, clock=_now),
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
        kill_switch_starter: Starts the kill-switch workflow; a lazy Temporal one when omitted
            (the halt is written first, so a dead Temporal still blocks trading).

    Returns:
        The app. Its engine is in `app.state.engine` and is disposed on shutdown.
    """
    configure_logging()  # before the settings: a bad one must be one JSON line too
    settings = settings or TradingSettings()
    database = database or DatabaseSettings()
    auth = auth or AuthSettings()
    stop_observing = observe_process(ObservabilitySettings(), log_level=settings.log_level)
    engine = create_database_engine(database)
    # LEARN: JWKSClient chỉ gọi core khi cần khoá, nên core chết thì trading vẫn phục vụ
    # nhờ khoá đã cache.
    http_client = internal_client()
    prices = market_client(settings)
    quiet_http_logs()
    key_source = keys or JWKSClient(http_client, auth.jwks_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await prices.aclose()
        await http_client.aclose()
        await engine.dispose()
        stop_observing()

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
    starter = kill_switch_starter or TemporalKillSwitchStarter(_temporal_client_factory())
    _include_trading_routers(app, settings, prices=prices, starter=starter)
    observe_app(app, engine)
    return app
