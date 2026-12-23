"""The testnet smoke never releases a halt it did not engage (final review S7)."""

import pytest
from testnet_stack import require_not_halted


class FakeHub:
    def __init__(self, *, halted: bool) -> None:
        self.is_halted = halted
        self.released = False

    async def halted(self) -> bool:
        return self.is_halted

    async def release(self) -> None:
        self.released = True


async def test_smoke_stops_and_asks_for_a_manual_release_when_already_halted() -> None:
    hub = FakeHub(halted=True)

    with pytest.raises(pytest.fail.Exception, match="release it by hand"):
        await require_not_halted(hub)

    assert hub.released is False


async def test_smoke_goes_on_when_trading_is_not_halted() -> None:
    hub = FakeHub(halted=False)

    await require_not_halted(hub)

    assert hub.released is False
