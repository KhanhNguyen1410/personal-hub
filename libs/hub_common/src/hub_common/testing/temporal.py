"""Test helpers for workflows: a time-skipping server and replay of recorded histories.

Tests that use `time_skipping_env` must run on the session event loop:
`pytestmark = pytest.mark.asyncio(loop_scope="session")`.
"""

import asyncio
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import pytest
import pytest_asyncio
from temporalio.client import WorkflowHistory
from temporalio.contrib.opentelemetry import TracingInterceptor
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Replayer

from hub_common.temporal.client import DATA_CONVERTER
from hub_common.testing.tracing import in_memory_spans


# LEARN: lần đầu SDK tải binary test server (~30 MB) về thư mục cache, nên cần mạng một lần.
# Scope session: khởi động server mất vài giây, dùng chung cho mọi test là đủ vì mỗi test tự đặt
# workflow id và task queue riêng.
@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def time_skipping_env() -> AsyncIterator[WorkflowEnvironment]:
    """A local Temporal test server whose clock jumps ahead whenever workflows only wait."""
    in_memory_spans()  # as in production: without a real span, no header crosses a workflow
    env = await WorkflowEnvironment.start_time_skipping(
        data_converter=DATA_CONVERTER, interceptors=[TracingInterceptor()]
    )
    try:
        yield env
    finally:
        await env.shutdown()


# WATCH: time-skipping server không có Schedule (`CreateSchedule ... unimplemented`); test Schedule
# cần dev server thật. Lần đầu SDK tải Temporal CLI về cache (cần mạng một lần).
@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def local_temporal_env() -> AsyncIterator[WorkflowEnvironment]:
    """A Temporal dev server with a real clock: Schedules work, time does not jump."""
    in_memory_spans()  # as in production: without a real span, no header crosses a workflow
    env = await WorkflowEnvironment.start_local(
        data_converter=DATA_CONVERTER, interceptors=[TracingInterceptor()]
    )
    try:
        yield env
    finally:
        await env.shutdown()


async def replay_directory(path: Path, workflows: Sequence[type]) -> int:
    """Replay every `*.json` history under `path` against `workflows`; return how many ran.

    A history the current code cannot replay raises (non-determinism). An empty directory fails
    the test: a replay test that checks nothing must not pass.
    """
    files = await asyncio.to_thread(lambda: sorted(path.glob("*.json")))
    if not files:
        pytest.fail(f"no workflow history to replay in {path}")
    replayer = Replayer(
        workflows=workflows,
        data_converter=DATA_CONVERTER,
        # The production client has it, so replay must prove it adds no command.
        interceptors=[TracingInterceptor()],
    )
    for file in files:
        text = await asyncio.to_thread(file.read_text, encoding="utf-8")
        history = WorkflowHistory.from_json(file.stem, text)
        # WATCH: replay_workflow mặc định ném lỗi khi lệch; đừng đặt raise_on_replay_failure=False.
        await replayer.replay_workflow(history)
    return len(files)
