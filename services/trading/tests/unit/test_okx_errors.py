"""How `OkxClient` and `OkxExchange` classify failures; this decides if an order is re-checked."""

from dataclasses import replace
from typing import Any

import httpx
import pytest
import respx
from okx_fixtures import load_fixture
from okx_replay import (
    BASE,
    ENTRY,
    SYMBOL,
    TEST_KEY,
    TEST_PASSPHRASE,
    TEST_SECRET,
    replay_router,
)
from pydantic import SecretStr

from trading.adapters.okx.exchange import OkxExchange
from trading.adapters.okx.signing import sign
from trading.domain.errors import (
    ExchangeAuthFailed,
    ExchangeRejected,
    ExchangeUnavailable,
    OrderOutcomeUnknown,
)


def body(code: str, data: list[dict[str, Any]] | None = None) -> httpx.Response:
    return httpx.Response(200, json={"code": code, "msg": "boom", "data": data or []})


@respx.mock
async def test_read_timeout_on_place_entry_is_outcome_unknown(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    respx.post(f"{BASE}/api/v5/trade/order").mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.place_entry(ENTRY)


@respx.mock
async def test_connect_error_on_place_entry_is_outcome_unknown(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    respx.post(f"{BASE}/api/v5/trade/order").mock(side_effect=httpx.ConnectError("down"))

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.place_entry(ENTRY)


@respx.mock
async def test_http_5xx_on_place_entry_is_outcome_unknown(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    respx.post(f"{BASE}/api/v5/trade/order").mock(return_value=httpx.Response(502))

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.place_entry(ENTRY)


@respx.mock
async def test_read_timeout_on_close_position_is_outcome_unknown(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    respx.post(f"{BASE}/api/v5/trade/close-position").mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.close_position(SYMBOL, "hubclose0001")


@respx.mock
async def test_rate_limit_on_place_entry_is_outcome_unknown(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    respx.post(f"{BASE}/api/v5/trade/order").mock(return_value=body("50011"))

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.place_entry(ENTRY)


@respx.mock
async def test_read_timeout_on_last_price_is_exchange_unavailable(exchange: OkxExchange) -> None:
    respx.get(f"{BASE}/api/v5/market/ticker").mock(side_effect=httpx.ReadTimeout("slow"))

    with pytest.raises(ExchangeUnavailable):
        await exchange.last_price(SYMBOL)


@respx.mock
@pytest.mark.parametrize("code", ["50011", "50001", "50004", "50013"])
async def test_busy_codes_are_exchange_unavailable(exchange: OkxExchange, code: str) -> None:
    respx.get(f"{BASE}/api/v5/market/ticker").mock(return_value=body(code))

    with pytest.raises(ExchangeUnavailable) as caught:
        await exchange.last_price(SYMBOL)

    assert caught.value.code == code


@respx.mock
@pytest.mark.parametrize("code", ["50102", "50103", "50105", "50111", "50112", "50113", "50114"])
async def test_auth_codes_are_auth_failed(exchange: OkxExchange, code: str) -> None:
    respx.get(f"{BASE}/api/v5/market/ticker").mock(return_value=body(code))

    with pytest.raises(ExchangeAuthFailed):
        await exchange.last_price(SYMBOL)


@respx.mock
async def test_business_code_is_rejected_with_code_and_message(exchange: OkxExchange) -> None:
    respx.get(f"{BASE}/api/v5/market/ticker").mock(return_value=body("51001"))

    with pytest.raises(ExchangeRejected) as caught:
        await exchange.last_price(SYMBOL)

    assert (caught.value.code, caught.value.message) == ("51001", "boom")


@respx.mock
async def test_per_order_scode_rejects_the_order_not_unknown(exchange: OkxExchange) -> None:
    replay_router(respx.mock)
    respx.post(f"{BASE}/api/v5/trade/order").mock(
        return_value=httpx.Response(200, json=load_fixture("order_error_insufficient_margin"))
    )

    with pytest.raises(ExchangeRejected) as caught:
        await exchange.place_entry(ENTRY)

    assert caught.value.code == "51008"


@respx.mock
async def test_invalid_client_order_id_is_refused_before_sending(exchange: OkxExchange) -> None:
    route = respx.post(f"{BASE}/api/v5/trade/order").mock(return_value=body("0"))

    for client_order_id in ("has-dash", "x" * 33, ""):
        with pytest.raises(ValueError, match="clOrdId"):
            await exchange.place_entry(replace(ENTRY, client_order_id=client_order_id))

    assert route.call_count == 0


@respx.mock
async def test_private_calls_carry_demo_header_and_signature_headers(exchange: OkxExchange) -> None:
    route = respx.get(f"{BASE}/api/v5/account/balance").mock(
        return_value=httpx.Response(200, json=load_fixture("balance"))
    )

    await exchange.equity()

    headers = route.calls[0].request.headers
    assert headers["x-simulated-trading"] == "1"
    assert headers["OK-ACCESS-KEY"] == TEST_KEY
    assert headers["OK-ACCESS-PASSPHRASE"] == TEST_PASSPHRASE
    assert headers["OK-ACCESS-TIMESTAMP"].endswith("Z")
    assert headers["OK-ACCESS-SIGN"]


@respx.mock
async def test_public_calls_carry_demo_header_but_no_key(exchange: OkxExchange) -> None:
    route = respx.get(f"{BASE}/api/v5/market/ticker").mock(
        return_value=httpx.Response(200, json=load_fixture("ticker_BTC-USDT-SWAP"))
    )

    await exchange.last_price(SYMBOL)

    headers = route.calls[0].request.headers
    assert headers["x-simulated-trading"] == "1"
    assert "OK-ACCESS-KEY" not in headers


@respx.mock
async def test_signature_is_computed_over_the_exact_body_sent(exchange: OkxExchange) -> None:
    replay_router(respx.mock)

    await exchange.set_leverage(SYMBOL, 3)

    request = next(c.request for c in respx.calls if c.request.url.path.endswith("set-leverage"))
    expected = sign(
        secret=SecretStr(TEST_SECRET),
        timestamp=request.headers["OK-ACCESS-TIMESTAMP"],
        method="POST",
        request_path="/api/v5/account/set-leverage",
        body=request.content.decode(),
    )

    assert request.headers["OK-ACCESS-SIGN"] == expected
