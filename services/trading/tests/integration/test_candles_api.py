"""`GET /v1/candles` on the real app; the public Bybit API is `respx`."""

import httpx
import pytest
import respx
from bybit_fixtures import load_fixture
from trading_api import TradingApi

pytestmark = pytest.mark.integration

KLINE = "https://api.bybit.com/v5/market/kline"
CANDLES = "/v1/candles"
BTC_1M = {"symbol": "BTCUSDT", "interval": "1"}


@respx.mock
async def test_candles_are_strings_oldest_first(api: TradingApi) -> None:
    body = load_fixture("kline_1m_BTCUSDT")
    respx.get(KLINE).mock(return_value=httpx.Response(200, json=body))

    response = await api.client.get(CANDLES, params=BTC_1M, headers=api.auth("trading:read"))

    assert response.status_code == 200, response.text
    answer = response.json()
    assert (answer["symbol"], answer["interval"]) == ("BTCUSDT", "1")
    times = [c["open_at"] for c in answer["candles"]]
    assert times == sorted(times)
    newest = body["result"]["list"][0]
    last = answer["candles"][-1]
    assert [float(last[k]) for k in ("open", "high", "low", "close", "volume")] == [
        float(value) for value in newest[1:6]
    ]
    assert all(isinstance(last[k], str) for k in ("open", "high", "low", "close", "volume"))


@respx.mock
async def test_the_chart_asks_the_public_api_once_without_a_key(api: TradingApi) -> None:
    body = load_fixture("kline_1m_BTCUSDT")
    route = respx.get(KLINE).mock(return_value=httpx.Response(200, json=body))

    for _ in range(3):
        await api.client.get(CANDLES, params=BTC_1M, headers=api.auth("trading:read"))

    (call,) = route.calls
    assert dict(call.request.url.params) == {
        "category": "linear",
        "symbol": "BTCUSDT",
        "interval": "1",
        "limit": "300",
    }
    forbidden = ("x-bapi", "authorization", "cookie", "traceparent")
    assert not [h for h in call.request.headers if h.lower().startswith(forbidden)]


@respx.mock
@pytest.mark.parametrize(
    "changed",
    [
        {"symbol": "DOGEUSDT"},
        {"symbol": "BTCUSDT&limit=9"},
        {"interval": "2"},
        {"limit": "0"},
        {"limit": "1001"},
    ],
)
async def test_a_query_outside_the_settings_is_422_and_never_leaves(
    api: TradingApi, changed: dict[str, str]
) -> None:
    route = respx.get(KLINE)

    response = await api.client.get(
        CANDLES, params={**BTC_1M, **changed}, headers=api.auth("trading:read")
    )

    assert response.status_code == 422
    assert response.headers["Content-Type"] == "application/problem+json"
    assert route.call_count == 0


@respx.mock
@pytest.mark.parametrize(
    "answer",
    [
        httpx.ConnectTimeout("api.bybit.com timed out"),
        httpx.Response(500),
        httpx.Response(200, json={"retCode": 10006, "retMsg": "Too many visits"}),
    ],
    ids=["timeout", "http-500", "rate-limit"],
)
async def test_no_prices_is_503_and_does_not_name_the_host(
    api: TradingApi, answer: httpx.Response | Exception
) -> None:
    route = respx.get(KLINE)
    if isinstance(answer, httpx.Response):
        route.mock(return_value=answer)
    else:
        route.mock(side_effect=answer)

    response = await api.client.get(CANDLES, params=BTC_1M, headers=api.auth("trading:read"))

    assert response.status_code == 503
    assert response.headers["Content-Type"] == "application/problem+json"
    assert response.json()["type"] == "urn:hub:problem:prices-unavailable"
    assert not any(word in response.text for word in ("bybit.com", "https:", "symbol="))


async def test_candles_need_the_read_scope(api: TradingApi) -> None:
    assert (await api.client.get(CANDLES, params=BTC_1M)).status_code == 401
    refused = await api.client.get(CANDLES, params=BTC_1M, headers=api.auth("hub:read"))
    assert refused.status_code == 403
