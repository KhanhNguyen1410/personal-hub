"""The composition root really uses the metered audit log."""

import pytest
from core_api import PASSWORD, Api
from prometheus_client import REGISTRY

pytestmark = pytest.mark.integration


def failed_logins() -> float:
    return REGISTRY.get_sample_value("hub_auth_events_total", {"event": "login_failed"}) or 0


async def test_failed_login_through_the_api_is_counted(api: Api) -> None:
    await api.add_user()
    before = failed_logins()

    wrong = {"username": "khanh", "password": f"{PASSWORD}!"}
    assert (await api.client.post("/v1/auth/login", json=wrong)).status_code == 401

    assert failed_logins() == before + 1
