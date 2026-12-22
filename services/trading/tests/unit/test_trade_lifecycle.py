"""Pure parts of the trade lifecycle: order ids (decision #14), approval title (#13), fills."""

import uuid
from decimal import Decimal

from trading.domain.market import PlacedOrder, Side
from trading.domain.risk import OrderPlan
from trading.domain.trade import (
    MAX_TITLE_LENGTH,
    close_client_order_id,
    entry_client_order_id,
    entry_title,
    order_landed,
)

TRADE_ID = uuid.UUID("0f1e2d3c-4b5a-6978-8796-a5b4c3d2e1f0")


def plan(**overrides: object) -> OrderPlan:
    values: dict[str, object] = {
        "symbol": "BTC-USDT-SWAP",
        "side": Side.BUY,
        "qty": Decimal("0.06"),
        "leverage": 3,
        "entry_reference": Decimal("100000.0"),
        "stop_loss": Decimal("99000.0"),
        "take_profit": Decimal("102000.0"),
        "risk_amount": Decimal("68.358"),
    }
    values.update(overrides)
    return OrderPlan(**values)  # type: ignore[arg-type]


def order(status: str, filled: str) -> PlacedOrder:
    return PlacedOrder(
        client_order_id="abc",
        exchange_order_id="1",
        status=status,  # type: ignore[arg-type]
        filled_qty=Decimal(filled),
        avg_price=None,
    )


def test_entry_client_order_id_is_the_trade_id_hex() -> None:
    assert entry_client_order_id(TRADE_ID) == TRADE_ID.hex


def test_close_client_order_id_is_x_and_31_hex_characters() -> None:
    close_id = close_client_order_id(TRADE_ID)

    assert (close_id, len(close_id)) == ("x" + TRADE_ID.hex[:31], 32)


def test_entry_title_has_every_number_the_approver_needs() -> None:
    title = entry_title(plan(), strategy="rsi_trend")

    assert title == (
        "LONG BTC-USDT-SWAP 0.06 @ 100000.0 · SL 99000.0 · TP 102000.0 · rsi_trend"
        " · rủi ro 68.36 USDT"
    )


def test_entry_title_rounds_the_risk_up_never_down() -> None:
    title = entry_title(plan(risk_amount=Decimal("68.351")), strategy="rsi_trend")

    assert title.endswith("rủi ro 68.36 USDT")


def test_short_entry_title_says_short() -> None:
    assert entry_title(plan(side=Side.SELL), strategy="breakout_retest").startswith("SHORT ")


def test_entry_title_fits_core_title_limit_with_large_numbers() -> None:
    big = plan(
        qty=Decimal("123456.123456789"),
        entry_reference=Decimal("1234567.123456"),
        stop_loss=Decimal("1234567.123456"),
        take_profit=Decimal("1234567.123456"),
        risk_amount=Decimal("1234567.123456"),
    )

    assert len(entry_title(big, strategy="breakout_retest")) <= MAX_TITLE_LENGTH


def test_filled_order_landed() -> None:
    assert order_landed(order("filled", "0.06")) is True


def test_new_order_counts_as_landed() -> None:
    assert order_landed(order("new", "0")) is True


def test_rejected_order_without_fill_did_not_land() -> None:
    assert order_landed(order("rejected", "0")) is False


def test_cancelled_order_with_partial_fill_landed() -> None:
    assert order_landed(order("cancelled", "0.01")) is True
