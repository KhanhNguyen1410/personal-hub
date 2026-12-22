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
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Replayer


# LEARN: lần đầu SDK tải binary test server (~30 MB) về thư mục cache, nên cần mạng một lần.
# Scope session: khởi động server mất vài giây, dùng chung cho mọi test là đủ vì mỗi test tự đặt
# workflow id và task queue riêng.
@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def time_skipping_env() -> AsyncIterator[WorkflowEnvironment]:
    """A local Temporal test server whose clock jumps ahead whenever workflows only wait."""
    env = await WorkflowEnvironment.start_time_skipping()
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
    replayer = Replayer(workflows=workflows)
    for file in files:
        text = await asyncio.to_thread(file.read_text, encoding="utf-8")
        history = WorkflowHistory.from_json(file.stem, text)
        # WATCH: replay_workflow mặc định ném lỗi khi lệch; đừng đặt raise_on_replay_failure=False.
        await replayer.replay_workflow(history)
    return len(files)
