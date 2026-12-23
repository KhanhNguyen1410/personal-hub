"""Auth on the `trading` API, through the status route (business routes arrive in Task 6)."""

import pytest
from trading_api import TradingApi

pytestmark = pytest.mark.integration


async def test_status_without_token_is_401(api: TradingApi) -> None:
    response = await api.client.get("/v1/status")

    assert response.status_code == 401


async def test_status_with_only_hub_read_is_403(api: TradingApi) -> None:
    response = await api.client.get("/v1/status", headers=api.auth("hub:read"))

    assert response.status_code == 403


async def test_status_with_trading_read_reports_testnet(api: TradingApi) -> None:
    response = await api.client.get("/v1/status", headers=api.auth("trading:read"))

    assert response.status_code == 200
    assert response.json() == {"service": "trading", "environment": "testnet"}
