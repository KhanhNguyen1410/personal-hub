"""The exception tree has one root, so a caller can catch every deliberate trading error."""

from trading.domain.errors import TradingError


def test_trading_error_is_an_exception_with_its_message() -> None:
    error = TradingError("boom")

    assert isinstance(error, Exception)
    assert str(error) == "boom"
