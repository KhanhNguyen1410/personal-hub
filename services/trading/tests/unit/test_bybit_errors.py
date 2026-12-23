"""How the Bybit adapter classifies failures; this decides if an order is re-checked."""

from dataclasses import replace
from decimal import Decimal

import httpx
import pytest
import respx
from bybit_stub import BASE, TEST_KEY, TEST_SECRET, answer, listing, position_row
from pydantic import SecretStr

from trading.adapters.bybit.errors import check_body
from trading.adapters.bybit.exchange import BybitExchange
from trading.adapters.bybit.signing import sign
from trading.domain.errors import (
    ExchangeAuthFailed,
    ExchangeRejected,
    ExchangeUnavailable,
    OrderOutcomeUnknown,
)
from trading.domain.market import EntryOrder, Side

SYMBOL = "BTCUSDT"
ENTRY = EntryOrder(
    symbol=SYMBOL,
    side=Side.BUY,
    qty=Decimal("0.01"),
    stop_loss=Decimal(96500),
    take_profit=Decimal(99400),
    client_order_id="hubtest0001",
)
CREATE = f"{BASE}/v5/order/create"
TICKERS = f"{BASE}/v5/market/tickers"
FAILURES = [
    httpx.ReadTimeout("slow"),
    httpx.ConnectError("down"),
    httpx.RemoteProtocolError("cut"),
    httpx.Response(502),
    httpx.Response(403),
    answer(code=10006),
    answer(code=10016),
    answer(code=10000),
    answer(code=429),
    answer(code=10429),
    # 2xx JSON that is not a Bybit envelope (a proxy page, a truncated answer): after the request
    # left, an odd reply is "unknown", never "certainly refused" (final review S4).
    httpx.Response(200, json={"unexpected": True}),
    httpx.Response(200, json=["not", "an", "object"]),
]
IDS = [
    "read-timeout",
    "connect",
    "cut",
    "http-502",
    "http-403",
    "10006",
    "10016",
    "10000",
    "ret-429",
    "10429",
    "2xx-no-retcode",
    "2xx-not-object",
]


def mock(route: respx.Route, failure: Exception | httpx.Response) -> None:
    if isinstance(failure, httpx.Response):
        route.mock(return_value=failure)
    else:
        route.mock(side_effect=failure)


@respx.mock
@pytest.mark.parametrize("failure", FAILURES, ids=IDS)
async def test_failure_while_placing_is_outcome_unknown(
    exchange: BybitExchange, failure: Exception | httpx.Response
) -> None:
    mock(respx.post(CREATE), failure)

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.place_entry(ENTRY)


@respx.mock
@pytest.mark.parametrize("failure", FAILURES, ids=IDS)
async def test_failure_while_sending_a_close_is_outcome_unknown(
    exchange: BybitExchange, failure: Exception | httpx.Response
) -> None:
    respx.get(f"{BASE}/v5/position/list").mock(return_value=listing(position_row()))
    mock(respx.post(CREATE), failure)

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.close_position(SYMBOL, "hubclose0001")


@respx.mock
async def test_failure_reading_the_position_before_a_close_sends_nothing(
    exchange: BybitExchange,
) -> None:
    respx.get(f"{BASE}/v5/position/list").mock(side_effect=httpx.ReadTimeout("slow"))
    create = respx.post(CREATE).mock(return_value=answer())

    with pytest.raises(ExchangeUnavailable):
        await exchange.close_position(SYMBOL, "hubclose0001")

    assert create.call_count == 0


@respx.mock
async def test_duplicate_link_id_means_an_order_may_already_exist(exchange: BybitExchange) -> None:
    respx.post(CREATE).mock(return_value=answer(code=110072, msg="OrderLinkedID is duplicate"))

    with pytest.raises(OrderOutcomeUnknown):
        await exchange.place_entry(ENTRY)


@respx.mock
@pytest.mark.parametrize("failure", FAILURES, ids=IDS)
async def test_failure_while_reading_is_exchange_unavailable(
    exchange: BybitExchange, failure: Exception | httpx.Response
) -> None:
    mock(respx.get(TICKERS), failure)

    with pytest.raises(ExchangeUnavailable):
        await exchange.last_price(SYMBOL)


@respx.mock
@pytest.mark.parametrize("code", [10002, 10003, 10004, 10005, 10010, 33004])
async def test_auth_codes_are_auth_failed(exchange: BybitExchange, code: int) -> None:
    respx.get(TICKERS).mock(return_value=answer(code=code))

    with pytest.raises(ExchangeAuthFailed) as caught:
        await exchange.last_price(SYMBOL)

    assert caught.value.code == str(code)


@respx.mock
async def test_http_401_without_a_body_is_auth_failed(exchange: BybitExchange) -> None:
    respx.get(TICKERS).mock(return_value=httpx.Response(401))

    with pytest.raises(ExchangeAuthFailed):
        await exchange.last_price(SYMBOL)


@respx.mock
async def test_business_code_is_rejected_with_code_and_message(exchange: BybitExchange) -> None:
    respx.post(CREATE).mock(return_value=answer(code=110007, msg="ab not enough"))

    with pytest.raises(ExchangeRejected) as caught:
        await exchange.place_entry(ENTRY)

    assert (caught.value.code, caught.value.message) == ("110007", "ab not enough")


@respx.mock
async def test_invalid_client_order_id_is_refused_before_sending(exchange: BybitExchange) -> None:
    create = respx.post(CREATE).mock(return_value=answer())

    for client_order_id in ("has-dash", "x" * 33, ""):
        with pytest.raises(ValueError, match="clOrdId"):
            await exchange.place_entry(replace(ENTRY, client_order_id=client_order_id))

    assert create.call_count == 0


@respx.mock
async def test_private_calls_are_signed_over_the_exact_bytes_sent(
    exchange: BybitExchange,
) -> None:
    post = respx.post(f"{BASE}/v5/position/set-leverage").mock(return_value=answer())
    get = respx.get(f"{BASE}/v5/position/list").mock(return_value=listing())

    await exchange.set_leverage(SYMBOL, 3)
    await exchange.positions()

    for request, payload in (
        (post.calls[0].request, post.calls[0].request.content.decode()),
        (get.calls[0].request, get.calls[0].request.url.query.decode()),
    ):
        headers = request.headers
        assert headers["X-BAPI-API-KEY"] == TEST_KEY
        assert headers["X-BAPI-RECV-WINDOW"] == "5000"
        assert headers["X-BAPI-SIGN"] == sign(
            secret=SecretStr(TEST_SECRET),
            timestamp_ms=int(headers["X-BAPI-TIMESTAMP"]),
            api_key=TEST_KEY,
            recv_window_ms=5000,
            payload=payload,
        )


@respx.mock
async def test_public_calls_carry_no_key(exchange: BybitExchange) -> None:
    route = respx.get(TICKERS).mock(return_value=listing({"lastPrice": "1"}))

    await exchange.last_price(SYMBOL)

    assert not [h for h in route.calls[0].request.headers if h.lower().startswith("x-bapi")]


def test_an_auth_failure_does_not_repeat_what_the_exchange_echoes_back() -> None:
    # 10004 answers with the string that was signed, which holds the API key.
    echoed = "error sign! origin_string[1700000000000FAKEKEY1234567890FAKE5000]"

    with pytest.raises(ExchangeAuthFailed) as caught:
        check_body({"retCode": 10004, "retMsg": echoed})

    assert "FAKEKEY" not in str(caught.value)
    assert "10004" in str(caught.value)
