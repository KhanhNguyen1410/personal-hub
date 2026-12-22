"""Composition root: the only place that builds concrete objects and wires them together."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from hub_common.auth import AuthSettings, JWKSClient, KeySource, install_auth
from hub_common.db import DatabaseSettings, create_database_engine, database_check
from hub_common.log import configure_logging
from hub_common.web import RequestIdMiddleware, install_problem_handlers
from hub_common.web.health import health_router
from trading.adapters.http.manifest import build_manifest_router
from trading.adapters.http.problems import PROBLEMS
from trading.adapters.http.status import build_status_router
from trading.settings import TradingSettings


def create_app(
    settings: TradingSettings | None = None,
    database: DatabaseSettings | None = None,
    auth: AuthSettings | None = None,
    keys: KeySource | None = None,
) -> FastAPI:
    """Build the FastAPI app; uvicorn calls this with `--factory`.

    Args:
        settings: Service settings; read from `HUB_TRADING_*` when omitted.
        database: Database settings; read from `HUB_DB_*` when omitted.
        auth: Where to find the token issuer and its JWKS; read from `HUB_AUTH_*` when omitted.
        keys: Signing-key source; a `JWKSClient` on `auth.jwks_url` when omitted.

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
    app.include_router(build_status_router(settings.bybit_environment))
    return app
