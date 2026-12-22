"""Both strategies are registered by the name stored in the journal."""

from decimal import Decimal

from builders import candles_from_closes

from trading.domain.strategies import STRATEGIES, BreakoutRetest, RsiTrend


def test_registry_has_both_strategies_by_name() -> None:
    assert set(STRATEGIES) == {"rsi_trend", "breakout_retest"}
    assert isinstance(STRATEGIES["rsi_trend"], RsiTrend)
    assert isinstance(STRATEGIES["breakout_retest"], BreakoutRetest)
    assert all(s.name == name for name, s in STRATEGIES.items())


def test_required_candles_match_the_plan() -> None:
    assert STRATEGIES["rsi_trend"].required_candles == 215
    assert STRATEGIES["breakout_retest"].required_candles == 27


def test_strategy_with_too_few_candles_returns_none() -> None:
    for strategy in STRATEGIES.values():
        candles = candles_from_closes([Decimal(100)] * (strategy.required_candles - 1))

        assert strategy.evaluate(candles) is None
