"""Composition root: the only place that builds concrete objects and wires them together."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI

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
from learning.adapters.db.documents import SqlDocumentRepository
from learning.adapters.db.notes import SqlNoteRepository
from learning.adapters.db.tasks import SqlTaskRepository
from learning.adapters.http.documents import DocumentsDeps, build_documents_router
from learning.adapters.http.manifest import build_manifest_router
from learning.adapters.http.notes import build_notes_router
from learning.adapters.http.problems import PROBLEMS
from learning.adapters.http.tasks import build_tasks_router
from learning.adapters.storage.local import LocalStorage
from learning.adapters.temporal.activities import MorningPlanActivities
from learning.application.documents import DeleteDocument, RenameDocument, UploadDocument
from learning.application.morning_plan import ListDueTasks, RescheduleOverdue
from learning.application.notes import CreateNote, UpdateNote
from learning.application.tasks import CreateTask, UpdateTask
from learning.settings import LearningSettings


def _utc_now() -> datetime:
    return datetime.now(UTC)


def create_app(
    settings: LearningSettings | None = None,
    database: DatabaseSettings | None = None,
    auth: AuthSettings | None = None,
    keys: KeySource | None = None,
) -> FastAPI:
    """Build the FastAPI app; uvicorn calls this with `--factory`.

    Args:
        settings: Service settings; read from `HUB_LEARNING_*` when omitted.
        database: Database settings; read from `HUB_DB_*` when omitted.
        auth: Where to find the token issuer and its JWKS; read from `HUB_AUTH_*` when omitted.
        keys: Signing-key source; a `JWKSClient` on `auth.jwks_url` when omitted.

    Returns:
        The app. Its engine is in `app.state.engine` and is disposed on shutdown.
    """
    configure_logging()  # before the settings: a bad one must be one JSON line too
    settings = settings or LearningSettings()
    database = database or DatabaseSettings()
    auth = auth or AuthSettings()
    stop_observing = observe_process(ObservabilitySettings(), log_level=settings.log_level)
    storage = LocalStorage(settings.files_dir)  # fails now, not at the first upload
    engine = create_database_engine(database)
    # LEARN: JWKSClient chỉ gọi core khi cần khoá, không gọi trong đường xử lý request, nên core
    # chết thì learning vẫn phục vụ nhờ khoá đã cache (G2).
    http_client = internal_client()
    key_source = keys or JWKSClient(http_client, auth.jwks_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await http_client.aclose()
        await engine.dispose()
        stop_observing()

    app = FastAPI(lifespan=lifespan, title="hub learning")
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
    tasks = SqlTaskRepository(engine)
    app.include_router(
        build_tasks_router(
            tasks=tasks,
            create=CreateTask(tasks=tasks, clock=_utc_now),
            update=UpdateTask(tasks=tasks, clock=_utc_now),
            clock=_utc_now,
        )
    )
    notes = SqlNoteRepository(engine)
    app.include_router(
        build_notes_router(
            notes=notes,
            create=CreateNote(notes=notes, clock=_utc_now),
            update=UpdateNote(notes=notes, clock=_utc_now),
        )
    )
    stored_documents = SqlDocumentRepository(engine)
    app.include_router(
        build_documents_router(
            DocumentsDeps(
                documents=stored_documents,
                storage=storage,
                upload=UploadDocument(
                    documents=stored_documents,
                    storage=storage,
                    clock=_utc_now,
                    max_bytes=settings.max_upload_bytes,
                ),
                rename=RenameDocument(documents=stored_documents),
                delete=DeleteDocument(documents=stored_documents, storage=storage),
            )
        )
    )
    observe_app(app, engine)
    return app


@asynccontextmanager
async def build_worker_dependencies(
    settings: LearningSettings,
    database: DatabaseSettings,
    service_client: ServiceClientSettings,
) -> AsyncIterator[list[Callable[..., object]]]:
    """The activities of the `learning` worker, open for as long as the block runs.

    The worker reaches core with its own service token (`learning-worker`), never a user's.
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
    tasks = SqlTaskRepository(engine)
    morning = MorningPlanActivities(
        list_due=ListDueTasks(tasks=tasks),
        reschedule=RescheduleOverdue(tasks=tasks, clock=_utc_now),
    )
    approvals = ApprovalActivities(core)
    try:
        yield [
            morning.list_due_tasks,
            morning.reschedule_tasks,
            approvals.create_approval,
            approvals.read_approval,
            approvals.expire_approval,
            approvals.send_notification,
        ]
    finally:
        await core.aclose()
        await token_http.aclose()
        await engine.dispose()
