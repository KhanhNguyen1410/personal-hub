"""`TradeActivities`: what each activity hands to its use case."""

import uuid
from decimal import Decimal
from types import SimpleNamespace
from typing import cast

import pytest
from trade_fakes import PLAN, SIGNAL, TRADE_ID

from trading.adapters.temporal.activities import RecheckRequest, TradeActivities
from trading.application.trade import Accepted, TradeUseCases
from trading.domain.market import Signal


@pytest.mark.parametrize(("sent", "expected"), [("0.06", Decimal("0.06")), (None, None)])
async def test_recheck_hands_the_approved_qty_to_the_use_case(
    sent: str | None, expected: Decimal | None
) -> None:
    # Dropping it would silently remove the "never more than the human approved" cap.
    seen: list[tuple[uuid.UUID, Signal, Decimal | None]] = []

    async def recheck(
        trade_id: uuid.UUID, signal: Signal, approved_qty: Decimal | None = None
    ) -> Accepted:
        seen.append((trade_id, signal, approved_qty))
        return Accepted(trade_id=trade_id, plan=PLAN.to_domain())

    activities = TradeActivities(cast("TradeUseCases", SimpleNamespace(recheck=recheck)))

    await activities.recheck_and_size(
        RecheckRequest(trade_id=TRADE_ID, signal=SIGNAL, approved_qty=sent)
    )

    assert seen == [(uuid.UUID(TRADE_ID), SIGNAL.to_domain(), expected)]
