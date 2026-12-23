"""The SDK's own metrics: how the workers of a task queue are doing."""

import socket
import urllib.request

import pytest
from temporalio.testing import WorkflowEnvironment

from hub_common.temporal import TemporalSettings, connect

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_connect_serves_the_sdk_metrics_on_the_given_port(
    local_temporal_env: WorkflowEnvironment,
) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
    address = local_temporal_env.client.service_client.config.target_host
    settings = TemporalSettings(address=address, namespace="default")

    client = await connect(settings, metrics_port=port)
    await client.count_workflows()

    with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=2) as answer:  # noqa: ASYNC210
        body = answer.read().decode()
    assert "temporal_request" in body
