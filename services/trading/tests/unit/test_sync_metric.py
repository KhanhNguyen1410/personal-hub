"""The age of the last good sync: the only sign of life when Temporal itself is down."""

from typing import cast

import pytest
from prometheus_client import REGISTRY

from trading.adapters.temporal.ops_activities import SyncActivities
from trading.application.sync import SyncAccount, SyncReport
from trading.domain.errors import ExchangeUnavailable

GAUGE = "hub_trading_last_sync_timestamp_seconds"


class FakeSync:
    def __init__(self, *, down: bool = False) -> None:
        self._down = down

    async def __call__(self) -> SyncReport:
        if self._down:
            message = "down"
            raise ExchangeUnavailable(message)
        return SyncReport(closed=0, notes=())


def last_sync() -> float:
    return REGISTRY.get_sample_value(GAUGE) or 0


def activities(sync: FakeSync) -> SyncActivities:
    return SyncActivities(cast("SyncAccount", sync))


async def test_last_sync_gauge_moves_when_sync_succeeds() -> None:
    before = last_sync()

    await activities(FakeSync()).sync_account()

    assert last_sync() > before


async def test_last_sync_gauge_does_not_move_when_sync_fails() -> None:
    await activities(FakeSync()).sync_account()
    before = last_sync()

    with pytest.raises(ExchangeUnavailable):
        await activities(FakeSync(down=True)).sync_account()

    assert last_sync() == before
