"""The request id follows a request into its workflow; failures are logged once, at the end.

On the dev server, not the time-skipping one: only a real server sends `retry_policy` to the
activity and knows Schedules.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

import pytest
import structlog
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from structlog.testing import capture_logs
from temporal_context import (
    ChildWorkflow,
    ContextProbe,
    FailingWorkflow,
    FlakyDependencyError,
    ParentWorkflow,
    always_fails,
)
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleSpec,
    WorkflowFailureError,
)
from temporalio.testing import ActivityEnvironment, WorkflowEnvironment
from temporalio.worker import ExecuteActivityInput, Worker

from hub_common.correlation import request_context, request_id_var
from hub_common.log import configure_logging
from hub_common.otel import instrument_app
from hub_common.temporal.interceptors import (
    LAST_ATTEMPT_EVENT,
    RETRY_EVENT,
    ActivityContextInterceptor,
)
from hub_common.web import RequestIdMiddleware

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-activity-context"
WAIT_SECONDS = 15


@asynccontextmanager
async def running_worker(client: Client, probe: ContextProbe) -> AsyncIterator[None]:
    async with Worker(
        client,
        task_queue=TASK_QUEUE,
        workflows=[ParentWorkflow, ChildWorkflow, FailingWorkflow],
        activities=[probe.record_id, always_fails],
        interceptors=[ActivityContextInterceptor()],
    ):
        yield


def read_lines(capsys: pytest.CaptureFixture[str]) -> list[dict[str, object]]:
    return [
        json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")
    ]


async def failures_of(
    env: WorkflowEnvironment, capsys: pytest.CaptureFixture[str], kind: str, attempts: int
) -> list[tuple[object, object, object]]:
    configure_logging()
    async with running_worker(env.client, ContextProbe()):
        with pytest.raises(WorkflowFailureError):
            await env.client.execute_workflow(
                FailingWorkflow.run,
                args=[kind, attempts],
                id=f"test.failing.{uuid4()}",
                task_queue=TASK_QUEUE,
            )
    return [
        (line["event"], line["level"], line["attempt"])
        for line in read_lines(capsys)
        if line["event"] in {LAST_ATTEMPT_EVENT, RETRY_EVENT}
    ]


async def test_activity_and_child_workflow_log_the_id_of_the_starting_request(
    local_temporal_env: WorkflowEnvironment, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    probe, request_id = ContextProbe(), str(uuid4())

    async with running_worker(local_temporal_env.client, probe):
        with request_context(request_id):
            await local_temporal_env.client.execute_workflow(
                ParentWorkflow.run, id=f"test.parent.{uuid4()}", task_queue=TASK_QUEUE
            )

    assert probe.seen == [("parent", request_id), ("child", request_id)]
    logged = [line for line in read_lines(capsys) if line["event"] == "probe_ran"]
    assert [line["request_id"] for line in logged] == [request_id, request_id]
    assert all(line["activity"] == "record_id" and line["attempt"] == 1 for line in logged)
    assert str(logged[0]["workflow_id"]).startswith("test.parent.")
    assert UUID(str(logged[0]["workflow_run_id"]))


async def test_scheduled_run_uses_its_run_id_as_request_id(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    client, probe = local_temporal_env.client, ContextProbe()
    workflow_id = f"test.scheduled.{uuid4()}"
    action = ScheduleActionStartWorkflow(ParentWorkflow.run, id=workflow_id, task_queue=TASK_QUEUE)
    handle = await client.create_schedule(
        f"test-schedule-{uuid4()}", Schedule(action=action, spec=ScheduleSpec())
    )
    try:
        async with running_worker(client, probe):
            await handle.trigger()
            run_id = await scheduled_result(client, workflow_id)
    finally:
        await handle.delete()

    assert probe.seen[0] == ("parent", run_id)


async def scheduled_result(client: Client, workflow_id: str) -> str:
    """The Schedule adds a timestamp to the id, so find the run through visibility."""
    async with asyncio.timeout(WAIT_SECONDS):
        while True:
            query = f'WorkflowId STARTS_WITH "{workflow_id}"'
            async for found in client.list_workflows(query):
                result: str = await client.get_workflow_handle(found.id).result()
                return result
            await asyncio.sleep(0.1)  # visibility is eventually consistent; no event to await


async def test_only_the_last_attempt_is_logged_as_error(
    local_temporal_env: WorkflowEnvironment, capsys: pytest.CaptureFixture[str]
) -> None:
    logged = await failures_of(local_temporal_env, capsys, "flaky", attempts=2)

    assert logged == [(RETRY_EVENT, "warning", 1), (LAST_ATTEMPT_EVENT, "error", 2)]


@pytest.mark.parametrize("kind", ["permanent", "non_retryable"])
async def test_non_retryable_failure_is_an_error_on_the_first_attempt(
    local_temporal_env: WorkflowEnvironment, capsys: pytest.CaptureFixture[str], kind: str
) -> None:
    logged = await failures_of(local_temporal_env, capsys, kind, attempts=3)

    assert logged == [(LAST_ATTEMPT_EVENT, "error", 1)]


async def test_outage_tolerant_activity_reports_an_error_once_at_the_fifth_attempt(
    local_temporal_env: WorkflowEnvironment, capsys: pytest.CaptureFixture[str]
) -> None:
    logged = await failures_of(local_temporal_env, capsys, "flaky", attempts=8)

    errors = [attempt for _, level, attempt in logged if level == "error"]
    assert errors == [5, 8]  # the fifth, and the one that gives up
    assert len(logged) == 8


async def test_interceptor_reraises_the_original_exception_type() -> None:
    environment = ActivityEnvironment()
    inbound = ActivityContextInterceptor().intercept_activity(_Terminal())  # type: ignore[arg-type]

    with capture_logs(), pytest.raises(FlakyDependencyError):
        await environment.run(inbound.execute_activity, _input())

    assert request_id_var.get() is None
    assert structlog.contextvars.get_contextvars() == {}


async def test_missing_retry_policy_counts_as_the_last_attempt() -> None:
    environment = ActivityEnvironment()
    inbound = ActivityContextInterceptor().intercept_activity(_Terminal())  # type: ignore[arg-type]

    with capture_logs() as logs, pytest.raises(FlakyDependencyError):
        await environment.run(inbound.execute_activity, _input())

    assert [(entry["event"], entry["log_level"]) for entry in logs] == [
        (LAST_ATTEMPT_EVENT, "error")
    ]


async def test_cancelled_activity_is_not_logged_as_a_failure() -> None:
    environment = ActivityEnvironment()
    terminal = _Terminal(asyncio.CancelledError())
    inbound = ActivityContextInterceptor().intercept_activity(terminal)  # type: ignore[arg-type]

    with capture_logs() as logs, pytest.raises(asyncio.CancelledError):
        await environment.run(inbound.execute_activity, _input())

    assert logs == []


class _Terminal:
    """The end of the interceptor chain: an activity that raises."""

    def __init__(self, error: BaseException | None = None) -> None:
        self._error = error or FlakyDependencyError("down")

    async def execute_activity(self, _: ExecuteActivityInput) -> None:
        raise self._error


def _input() -> ExecuteActivityInput:
    return ExecuteActivityInput(fn=always_fails, args=["flaky"], executor=None, headers={})


async def test_one_trace_spans_http_workflow_and_activity(
    local_temporal_env: WorkflowEnvironment, spans: InMemorySpanExporter
) -> None:
    client, probe, request_id = local_temporal_env.client, ContextProbe(), str(uuid4())
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.post("/start")
    async def start() -> None:
        await client.execute_workflow(
            ParentWorkflow.run, id=f"test.traced.{uuid4()}", task_queue=TASK_QUEUE
        )

    instrument_app(app)
    transport = ASGITransport(app=app)
    async with (
        running_worker(client, probe),
        AsyncClient(transport=transport, base_url="http://test") as http,
    ):
        await http.post("/start", headers={"X-Request-Id": request_id})

    finished = {span.name: span for span in spans.get_finished_spans()}
    server, activity_span = finished["POST /start"], finished["RunActivity:record_id"]
    assert {span.context.trace_id for span in finished.values()} == {server.context.trace_id}
    assert "RunWorkflow:ParentWorkflow" in finished
    assert activity_span.attributes is not None
    assert activity_span.attributes["hub.request_id"] == request_id


async def test_failed_activity_span_has_error_status(
    local_temporal_env: WorkflowEnvironment,
    spans: InMemorySpanExporter,
    capsys: pytest.CaptureFixture[str],
) -> None:
    await failures_of(local_temporal_env, capsys, "flaky", attempts=1)

    (failed,) = [s for s in spans.get_finished_spans() if s.name == "RunActivity:always_fails"]
    assert failed.status.status_code is StatusCode.ERROR
