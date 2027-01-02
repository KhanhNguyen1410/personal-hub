"""The worker registers every activity its workflows call, and nothing twice."""

from collections import Counter
from typing import Final

from pydantic import SecretStr
from temporalio import activity
from temporalio.client import Client

from hub_common.auth import ServiceClientSettings
from hub_common.db import DatabaseSettings
from ops.bootstrap import build_worker_dependencies
from ops.settings import OpsSettings
from ops.worker import WORKFLOWS

REQUIRED: Final = {
    "check_components",
    "open_incident",
    "record_incident",
    "is_down",
    "run_playbook",
    # ask_approval and the notification (core)
    "create_approval",
    "read_approval",
    "expire_approval",
    "send_notification",
}
DATABASE: Final = DatabaseSettings(
    host="localhost", name="hub", user="ops_svc", password=SecretStr("x")
)
SERVICE: Final = ServiceClientSettings(
    token_url="http://core:8000/v1/auth/token",
    client_id="ops-worker",
    client_secret=SecretStr("secret"),
)


async def test_every_activity_the_workflows_call_is_registered_once() -> None:
    client = await Client.connect("127.0.0.1:1", lazy=True)

    async with build_worker_dependencies(client, OpsSettings(), DATABASE, SERVICE) as activities:
        names = Counter(activity._Definition.must_from_callable(a).name for a in activities)

    assert names == Counter(REQUIRED)


def test_both_workflows_are_registered() -> None:
    assert {w.__name__ for w in WORKFLOWS} == {"HealthCheckWorkflow", "RecoverWorkflow"}
