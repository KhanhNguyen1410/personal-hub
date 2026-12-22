"""`ScanMarket`: every symbol × strategy on closed candles only (plan-p4 Task 8)."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

from builders import candles_from_closes
from fake_exchange import FakeExchange

from trading.application.scan import ScanMarket
from trading.domain.market import Candle, Side, Signal

SYMBOLS = ("BTC-USDT-SWAP", "ETH-USDT-SWAP")


@dataclass
class RecordingStrategy:
    """Sees what the scan hands it; signals on every symbol when `fire` is set."""

    name: str
    required_candles: int
    fire: bool = False
    seen: list[Sequence[Candle]] = field(default_factory=list)

    def evaluate(self, candles: Sequence[Candle]) -> Signal | None:
        self.seen.append(list(candles))
        if not self.fire:
            return None
        last = candles[-1]
        return Signal(
            symbol=last.symbol,
            side=Side.BUY,
            strategy=self.name,
            candle_open_at=last.open_at,
            entry=last.close,
            stop_loss=last.close - 10,
            take_profit=last.close + 20,
        )


def exchange_with_candles() -> FakeExchange:
    exchange = FakeExchange()
    for symbol in SYMBOLS:
        closed = candles_from_closes(range(100, 130), symbol=symbol)
        forming = candles_from_closes([9999], symbol=symbol)[0]
        exchange.seed_candles(symbol, closed=closed, open_candle=forming)
    return exchange


async def test_scan_uses_only_closed_candles() -> None:
    strategy = RecordingStrategy(name="probe", required_candles=10)
    scan = ScanMarket(
        market=exchange_with_candles(), symbols=SYMBOLS, strategies={"probe": strategy}
    )

    await scan()

    assert strategy.seen, "the strategy was never asked"
    for window in strategy.seen:
        assert all(c.close != Decimal(9999) for c in window)  # the forming candle never leaks in
        assert window[-1].close == Decimal(129)


async def test_scan_asks_each_strategy_for_every_symbol() -> None:
    first = RecordingStrategy(name="a", required_candles=5)
    second = RecordingStrategy(name="b", required_candles=5)
    scan = ScanMarket(
        market=exchange_with_candles(), symbols=SYMBOLS, strategies={"a": first, "b": second}
    )

    await scan()

    assert {w[-1].symbol for w in first.seen} == set(SYMBOLS)
    assert {w[-1].symbol for w in second.seen} == set(SYMBOLS)


async def test_scan_reads_as_many_candles_as_the_hungriest_strategy_needs() -> None:
    small = RecordingStrategy(name="small", required_candles=5)
    large = RecordingStrategy(name="large", required_candles=20)
    scan = ScanMarket(
        market=exchange_with_candles(), symbols=SYMBOLS[:1], strategies={"s": small, "l": large}
    )

    await scan()

    assert len(small.seen[0]) == len(large.seen[0]) == 20


async def test_scan_returns_one_signal_per_firing_strategy_and_symbol() -> None:
    firing = RecordingStrategy(name="fires", required_candles=5, fire=True)
    quiet = RecordingStrategy(name="quiet", required_candles=5)
    scan = ScanMarket(
        market=exchange_with_candles(), symbols=SYMBOLS, strategies={"f": firing, "q": quiet}
    )

    signals = await scan()

    assert sorted((s.symbol, s.strategy) for s in signals) == [
        ("BTC-USDT-SWAP", "fires"),
        ("ETH-USDT-SWAP", "fires"),
    ]


async def test_scan_returns_nothing_when_no_strategy_fires() -> None:
    scan = ScanMarket(
        market=exchange_with_candles(),
        symbols=SYMBOLS,
        strategies={"q": RecordingStrategy(name="q", required_candles=5)},
    )

    assert await scan() == []
