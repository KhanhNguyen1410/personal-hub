"""Composition root: the only place that builds concrete objects and wires them together."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI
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
from hub_common.temporal.approval import ApprovalActivities
from hub_common.web import RequestIdMiddleware, install_problem_handlers
from hub_common.web.health import health_router
from hub_common.web.http_client import internal_client
from ops.adapters.db.incidents import SqlIncidents
from ops.adapters.db.playbook_runs import SqlPlaybookRuns
from ops.adapters.db.statuses import SqlStatuses
from ops.adapters.http.health import build_health_router
from ops.adapters.http.incidents import build_incidents_router
from ops.adapters.http.manifest import build_manifest_router
from ops.adapters.http.problems import PROBLEMS
from ops.adapters.runner_socket import RunnerSocket
from ops.adapters.service_probe import HttpServiceProbe
from ops.adapters.temporal.activities import OpsActivities
from ops.adapters.temporal.pollers import TemporalPollers
from ops.application.check_health import CheckHealth
from ops.application.queries import GetHealth
from ops.application.recover import IsDown, OpenIncident, RecordIncident, RunPlaybook
from ops.settings import OpsSettings


def create_app(
    settings: OpsSettings | None = None,
    database: DatabaseSettings | None = None,
    auth: AuthSettings | None = None,
    keys: KeySource | None = None,
) -> FastAPI:
    """Build the FastAPI app; uvicorn calls this with `--factory`.

    Args:
        settings: Service settings; read from `HUB_OPS_*` when omitted.
        database: Database settings; read from `HUB_DB_*` when omitted.
        auth: Where to find the token issuer and its JWKS; read from `HUB_AUTH_*` when omitted.
        keys: Signing-key source; a `JWKSClient` on `auth.jwks_url` when omitted.

    Returns:
        The app. Its engine is in `app.state.engine` and is disposed on shutdown.
    """
    configure_logging()  # before the settings: a bad one must be one JSON line too
    settings = settings or OpsSettings()
    database = database or DatabaseSettings()
    auth = auth or AuthSettings()
    stop_observing = observe_process(ObservabilitySettings(), log_level=settings.log_level)
    engine = create_database_engine(database)
    http_client = internal_client()
    key_source = keys or JWKSClient(http_client, auth.jwks_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await http_client.aclose()
        await engine.dispose()
        stop_observing()

    app = FastAPI(lifespan=lifespan, title="hub ops")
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
    get_health = GetHealth(statuses=SqlStatuses(engine), watched=settings.watched)
    app.include_router(build_health_router(get_health))
    app.include_router(build_incidents_router(SqlIncidents(engine)))
    observe_app(app, engine)
    return app


@asynccontextmanager
async def build_worker_dependencies(
    client: Client,
    settings: OpsSettings,
    database: DatabaseSettings,
    service_client: ServiceClientSettings,
) -> AsyncIterator[list[Callable[..., Any]]]:
    """The activities of the `ops` worker, open for as long as the block runs.

    It reaches core with its own service token (`ops-worker`), which may ask for an approval but
    not decide one.
    """
    engine = create_database_engine(database)
    instrument_engine(engine)
    timeout = settings.request_timeout_seconds
    token_http = internal_client(timeout=timeout)
    probe_http = internal_client()
    core = internal_client(
        base_url=settings.core_url,
        auth=ServiceTokenAuth(ServiceTokenProvider(token_http, service_client)),
        timeout=timeout,
    )
    pollers = TemporalPollers(client)
    incidents = SqlIncidents(engine)
    ops = OpsActivities(
        check=CheckHealth(
            workers=pollers,
            services=HttpServiceProbe(probe_http),
            statuses=SqlStatuses(engine),
            watched=settings.watched,
            clock=_utc_now,
        ),
        open_incident=OpenIncident(incidents=incidents, clock=_utc_now),
        record_incident=RecordIncident(incidents=incidents, clock=_utc_now),
        is_down=IsDown(workers=pollers, clock=_utc_now),
        run_playbook=RunPlaybook(
            runner=RunnerSocket(settings.runner_socket),
            runs=SqlPlaybookRuns(engine),
            clock=_utc_now,
        ),
    )
    approvals = ApprovalActivities(core)
    try:
        yield [
            *ops.all(),
            approvals.create_approval,
            approvals.read_approval,
            approvals.expire_approval,
            approvals.send_notification,
        ]
    finally:
        await core.aclose()
        await probe_http.aclose()
        await token_http.aclose()
        await engine.dispose()


def _utc_now() -> datetime:
    return datetime.now(UTC)
