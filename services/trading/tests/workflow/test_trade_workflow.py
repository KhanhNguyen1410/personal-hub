"""`TradeWorkflow` on a time-skipping server with fake activities (plan-p4 Task 7, Review Focus 1,
2, 4). The one rule above all: `place_entry` runs at most once, whatever fails."""

import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from datetime import timedelta
from typing import Any, get_args

import pytest
import pytest_asyncio
from approval_probe import APPROVAL_ID, FakeCore
from temporalio.client import WorkflowHandle
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker
from trade_fakes import SIGNAL, TRADE_ID, FakeTrading, PlaceMode

from hub_common.temporal.approval import SIGNAL as APPROVAL_SIGNAL
from trading.adapters.temporal.activities import Prepared
from trading.adapters.temporal.workflows import (
    RECONCILE,
    RECONCILE_BUDGET,
    TradeInput,
    TradeResult,
    TradeWorkflow,
    trade_workflow_id,
)
from trading.domain.errors import (
    ExchangeAuthFailed,
    ExchangeError,
    ExchangeRejected,
    ExchangeUnavailable,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

TASK_QUEUE = "test-trade"
STICKY_CACHE = 1000  # the SDK default
CLIENT_ORDER_ID = uuid.UUID(TRADE_ID).hex
Handle = WorkflowHandle[TradeWorkflow, TradeResult]
Start = Callable[[], Coroutine[Any, Any, Handle]]


@pytest.fixture
def trading() -> FakeTrading:
    return FakeTrading()


@pytest.fixture
def core() -> FakeCore:
    approved_at_deadline = FakeCore()
    # Most tests want a yes without a signal: at the deadline the decision wins over expiry.
    approved_at_deadline.expire_status = "approved"
    return approved_at_deadline


def worker(
    env: WorkflowEnvironment, trading: FakeTrading, core: FakeCore, *, sticky: bool = True
) -> Worker:
    return Worker(
        env.client,
        task_queue=TASK_QUEUE,
        workflows=[TradeWorkflow],
        activities=[*trading.activities(), *core.activities()],
        # WATCH: worker có cache giữ workflow ở "sticky queue" riêng của nó; worker đó chết mà
        # test server không nhận được lệnh huỷ sticky thì workflow task kẹt ở queue chết.
        max_cached_workflows=STICKY_CACHE if sticky else 0,
    )


async def start_trade(env: WorkflowEnvironment) -> Handle:
    return await env.client.start_workflow(
        TradeWorkflow.run,
        TradeInput(signal=SIGNAL),
        id=f"test.trade.{uuid.uuid4()}",
        task_queue=TASK_QUEUE,
    )


@pytest_asyncio.fixture(loop_scope="session")
async def start(
    time_skipping_env: WorkflowEnvironment, trading: FakeTrading, core: FakeCore
) -> AsyncIterator[Start]:
    async def run() -> Handle:
        return await start_trade(time_skipping_env)

    async with worker(time_skipping_env, trading, core):
        yield run


async def test_rejected_by_risk_never_asks_for_approval(
    start: Start, trading: FakeTrading, core: FakeCore
) -> None:
    trading.prepared = Prepared(
        trade_id=TRADE_ID, plan=None, rejected="daily_loss_limit", status="rejected_by_risk"
    )

    result = await (await start()).result()

    assert (result.status, result.reason) == ("rejected_by_risk", "daily_loss_limit")
    assert (core.created, trading.calls["place_entry"]) == ([], 0)


async def test_declined_approval_places_no_order(
    start: Start, trading: FakeTrading, core: FakeCore
) -> None:
    core.reads.append("rejected")
    handle = await start()
    await core.is_created.wait()

    await handle.signal(APPROVAL_SIGNAL, APPROVAL_ID)

    result = await handle.result()
    assert (result.status, result.reason) == ("declined", "rejected")
    assert trading.statuses() == ["declined"]
    assert trading.calls["place_entry"] == 0


async def test_expired_approval_places_no_order(
    start: Start, trading: FakeTrading, core: FakeCore
) -> None:
    core.expire_status = "expired"

    result = await (await start()).result()  # the clock jumps past the approval deadline

    assert (result.status, result.reason) == ("declined", "expired")
    assert trading.calls["place_entry"] == 0


async def test_core_unreachable_for_the_approval_declines_without_order(
    start: Start, trading: FakeTrading, core: FakeCore
) -> None:
    core.expire_failures = 10**6  # core stays down past the approval's outage budget

    result = await (await start()).result()

    assert (result.status, result.reason) == ("declined", "approval_failed")
    assert trading.statuses() == ["declined"]
    assert trading.calls["place_entry"] == 0


async def test_approval_asks_with_the_trade_title_and_ten_minute_ttl(
    start: Start, core: FakeCore
) -> None:
    await (await start()).result()

    request = core.created[0]
    assert (request.kind, request.ttl_seconds) == ("trading.entry", 600)
    assert request.title == (
        "LONG BTCUSDT 0.06 @ 100000 · SL 99000.0 · TP 102000.0 · rsi_trend · rủi ro 68.36 USDT"
    )
    assert request.details["trade_id"] == TRADE_ID


async def test_approved_signal_places_one_entry_with_stop_loss(
    start: Start, trading: FakeTrading
) -> None:
    result = await (await start()).result()

    assert (result.trade_id, result.status) == (TRADE_ID, "open")
    assert (trading.calls["set_leverage"], trading.calls["place_entry"]) == (1, 1)
    assert trading.calls["verify_stop_loss"] == 1
    assert trading.statuses() == ["open"]
    assert trading.notifications[-1].title.startswith("Đã vào lệnh")


async def test_recheck_carries_the_approved_qty_so_the_order_never_exceeds_it(
    start: Start, trading: FakeTrading
) -> None:
    await (await start()).result()

    assert [r.approved_qty for r in trading.rechecks] == [trading.prepared.plan.qty]  # type: ignore[union-attr]


async def test_stale_price_after_approval_cancels_without_order(
    start: Start, trading: FakeTrading
) -> None:
    trading.stale = True

    result = await (await start()).result()

    assert (result.status, result.reason) == ("cancelled_stale", "stale_price")
    assert trading.calls["place_entry"] == 0


async def test_kill_switch_during_approval_blocks_the_order(
    start: Start, trading: FakeTrading, core: FakeCore
) -> None:
    core.reads.append("approved")
    handle = await start()
    await core.is_created.wait()
    trading.halted = True  # the kill switch turns on while the human looks at the request

    await handle.signal(APPROVAL_SIGNAL, APPROVAL_ID)

    result = await handle.result()
    assert (result.status, result.reason) == ("rejected_by_risk", "halted")
    assert trading.calls["place_entry"] == 0


async def test_kill_switch_between_recheck_and_place_blocks_the_order(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "halted"

    result = await (await start()).result()

    assert (result.status, result.reason) == ("rejected_by_risk", "halted")
    assert trading.on_exchange == set()
    assert trading.calls["verify_stop_loss"] == 0


async def test_recheck_failure_cancels_without_order(start: Start, trading: FakeTrading) -> None:
    trading.recheck_fails = True

    result = await (await start()).result()

    assert result.status == "cancelled_stale"
    assert trading.statuses() == ["cancelled"]
    assert trading.calls["place_entry"] == 0


async def test_place_timeout_reconciles_and_continues_when_order_exists(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "timeout_landed"  # Temporal's start-to-close timeout fires

    result = await (await start()).result()

    assert result.status == "open"
    assert trading.calls["reconcile_entry"] >= 1
    assert trading.marks[0][1].exchange_order_id == "ord-1"


async def test_lost_answer_reconciles_and_continues_when_order_exists(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "landed"

    result = await (await start()).result()

    assert result.status == "open"
    assert trading.calls["place_entry"] == 1


@pytest.mark.parametrize("mode", get_args(PlaceMode))
async def test_place_timeout_never_sends_a_second_order(
    start: Start, trading: FakeTrading, mode: PlaceMode
) -> None:
    trading.place_mode = mode

    await (await start()).result()

    assert trading.calls["place_entry"] == 1


@pytest.mark.parametrize("verify", [False, "invisible"])
async def test_no_branch_after_verify_sends_a_second_order(
    start: Start, trading: FakeTrading, verify: object
) -> None:
    trading.verify = verify  # type: ignore[assignment]
    trading.close_mode = "lost"

    await (await start()).result()

    assert (trading.calls["place_entry"], trading.calls["emergency_close"]) == (
        1,
        0 if verify == "invisible" else 1,
    )


async def test_order_not_found_after_reconcile_budget_marks_unknown_and_alerts(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "lost"

    result = await (await start()).result()

    assert (result.status, result.reason) == ("unknown", "order_not_found")
    assert trading.statuses() == ["order_lost"]
    assert critical_alert(trading).startswith(f"Kiểm tra tay lệnh {CLIENT_ORDER_ID}")
    # The whole budget is used, not just a fixed number of attempts.
    assert trading.first_lookup is not None
    assert trading.last_lookup is not None
    assert trading.last_lookup - trading.first_lookup >= RECONCILE_BUDGET - timedelta(seconds=15)


async def test_order_visible_only_after_100_seconds_still_opens(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "landed"
    trading.visible_after = timedelta(seconds=100)  # exchange trouble: lookups fail for a while

    result = await (await start()).result()

    assert result.status == "open"
    assert trading.calls["place_entry"] == 1
    assert trading.calls["reconcile_entry"] > 5  # more than HTTP_CALL's five attempts


async def test_failure_before_placing_closes_the_trade_unsent_and_alerts(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "crashed"  # the journal never reached `placing`: nothing was sent

    result = await (await start()).result()

    assert (result.status, result.reason) == ("cancelled_stale", "order_not_sent")
    assert trading.status.value == "cancelled_stale"
    assert critical_alert(trading).startswith(f"Kiểm tra tay lệnh {CLIENT_ORDER_ID}")
    assert trading.calls["place_entry"] == 1


async def test_alert_goes_out_even_when_the_journal_cannot_be_written(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "lost"
    trading.mark_lost_fails = True

    result = await (await start()).result()

    assert result.status == "unknown"
    assert critical_alert(trading).startswith(f"Kiểm tra tay lệnh {CLIENT_ORDER_ID}")


async def test_exchange_rejection_marks_failed_without_reconcile(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "rejected"

    result = await (await start()).result()

    assert (result.status, result.reason) == ("failed", "exchange_rejected:51008")
    assert trading.calls["reconcile_entry"] == 0
    assert trading.statuses() == []  # place_entry already wrote `failed`


async def test_missing_stop_loss_closes_position_immediately(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False

    result = await (await start()).result()

    assert (result.status, result.reason) == ("unknown", "stop_loss_missing")
    assert trading.calls["emergency_close"] == 1
    assert trading.statuses() == ["unknown"]
    assert trading.notifications[-1].severity == "critical"


async def test_lost_close_answer_is_reconciled_not_resent(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False
    trading.close_mode = "lost"

    result = await (await start()).result()

    assert result.status == "unknown"
    assert trading.calls["emergency_close"] == 1
    assert trading.calls["reconcile_close"] >= 1


async def test_position_never_visible_marks_unknown_without_closing(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = "invisible"

    result = await (await start()).result()

    assert (result.status, result.reason) == ("unknown", "position_not_visible")
    assert trading.calls["emergency_close"] == 0


async def test_position_gone_because_the_kill_switch_closed_it_ends_open_without_alarm(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = "invisible"
    trading.kill_switch_on = True  # the DB says halted: the kill closed what we just opened

    result = await (await start()).result()

    assert (result.status, result.reason) == ("open", None)  # sync books it closed from the pnl
    assert [name for name, _ in trading.marks] == ["open"]
    assert not [n for n in trading.notifications if n.severity == "critical"]
    assert trading.calls["emergency_close"] == 0


async def test_stopless_position_during_a_halt_is_still_emergency_closed_then_left_to_sync(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False  # the kill's cancel_all took the stop off
    trading.kill_switch_on = True

    result = await (await start()).result()

    # The global rule holds: no stop after the fill means a reduce-only close (harmless if the kill
    # already closed it). The trade is `open`; sync books it `closed` from the pnl.
    assert (result.status, trading.calls["emergency_close"]) == ("open", 1)
    assert [name for name, _ in trading.marks] == ["open"]
    assert not [n for n in trading.notifications if n.severity == "critical"]


async def test_stopless_position_during_a_halt_alerts_when_nobody_knows_if_the_close_landed(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False
    trading.kill_switch_on = True
    trading.close_mode = "lost"

    result = await (await start()).result()

    assert (result.status, trading.calls["emergency_close"]) == ("open", 1)
    assert critical_alert(trading).startswith("Lệnh")


async def test_dead_unfilled_close_is_not_reported_as_no_position(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False
    trading.close_mode = "dead"  # cancelled, filled 0: the stopless position is still there

    result = await (await start()).result()

    assert (result.status, result.reason) == ("unknown", "stop_loss_missing")
    alert = critical_alert(trading)
    assert "không còn vị thế" not in alert
    assert "vị thế còn" in alert


async def test_stopless_close_with_nothing_to_close_says_so(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False
    trading.close_mode = "flat"

    await (await start()).result()

    assert "không còn vị thế" in critical_alert(trading)


async def test_dead_unfilled_close_during_a_halt_alerts_that_the_position_remains(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False
    trading.kill_switch_on = True
    trading.close_mode = "dead"

    result = await (await start()).result()

    assert (result.status, trading.calls["emergency_close"]) == ("open", 1)
    assert "vị thế còn" in critical_alert(trading)


async def test_own_emergency_close_during_a_halt_is_not_credited_to_the_kill_switch(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False
    trading.kill_switch_on = True  # close_mode "closed": our own close filled

    await (await start()).result()

    last = trading.notifications[-1]
    assert last.severity == "info"
    assert "bị kill switch đóng" not in last.title
    assert "đóng khẩn cấp" in last.title


async def test_position_never_visible_with_the_kill_switch_off_still_alerts(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = "invisible"
    trading.kill_switch_on = False

    await (await start()).result()

    assert trading.calls["is_halted"] == 1
    assert critical_alert(trading).startswith("Không thấy vị thế")


async def test_worker_restart_between_place_and_verify_does_not_replace(
    time_skipping_env: WorkflowEnvironment, trading: FakeTrading, core: FakeCore
) -> None:
    trading.verify_blocks = True
    core.reads.append("approved")
    async with worker(time_skipping_env, trading, core, sticky=False):
        handle = await start_trade(time_skipping_env)
        # LEARN: chờ asyncio.Event thì đồng hồ KHÔNG nhảy (chỉ nhảy khi chờ `result()`), nên
        # duyệt bằng signal thay vì đợi tới hạn.
        await core.is_created.wait()
        await handle.signal(APPROVAL_SIGNAL, APPROVAL_ID)
        await trading.verifying.wait()  # the first worker dies while verifying

    trading.verify_blocks = False
    async with worker(time_skipping_env, trading, core):
        result = await handle.result()

    assert result.status == "open"
    assert trading.calls["place_entry"] == 1


def critical_alert(trading: FakeTrading) -> str:
    """Title of the first critical notification."""
    return next(n.title for n in trading.notifications if n.severity == "critical")


async def test_workflow_id_names_symbol_strategy_and_candle() -> None:
    assert trade_workflow_id(SIGNAL) == "trading.trade.BTCUSDT.rsi_trend.1797907500"


async def test_reconcile_policy_gives_up_at_once_on_auth_and_rejection_errors() -> None:
    # Carried item (c): a lookup that fails the same way every time must not spend the 2-minute
    # budget before the alert goes out.
    assert set(RECONCILE.non_retryable_error_types or []) == {
        ExchangeAuthFailed.__name__,
        ExchangeRejected.__name__,
    }


@pytest.mark.parametrize("error", [ExchangeAuthFailed, ExchangeRejected])
async def test_reconcile_that_fails_for_good_alerts_without_waiting_the_budget(
    start: Start, trading: FakeTrading, error: type[ExchangeError]
) -> None:
    trading.place_mode = "landed"
    trading.reconcile_error = error

    result = await (await start()).result()

    assert (result.status, result.reason) == ("unknown", "order_not_found")
    assert trading.calls["reconcile_entry"] == 1
    assert trading.calls["place_entry"] == 1
    assert critical_alert(trading).startswith(f"Kiểm tra tay lệnh {CLIENT_ORDER_ID}")


async def test_reconcile_that_only_fails_for_a_while_is_still_retried(
    start: Start, trading: FakeTrading
) -> None:
    trading.place_mode = "landed"
    trading.reconcile_error = ExchangeUnavailable
    trading.reconcile_error_calls = 3  # then it answers

    result = await (await start()).result()

    assert result.status == "open"
    assert trading.calls["reconcile_entry"] == 4


# --- code review C10: the alert goes out even when the journal cannot be written ----------------
async def test_a_stopless_position_is_reported_while_the_journal_is_down(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False
    trading.close_mode = "dead"
    trading.marks_fail = True

    result = await (await start()).result()

    assert (result.status, result.reason) == ("unknown", "stop_loss_missing")
    alert = critical_alert(trading)
    assert "thiếu SL" in alert
    assert "không ghi được nhật ký" in alert


async def test_an_invisible_position_is_reported_while_the_journal_is_down(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = "invisible"
    trading.marks_fail = True

    result = await (await start()).result()

    assert result.status == "unknown"
    assert critical_alert(trading).startswith("Không thấy vị thế")


async def test_a_stopless_position_during_a_halt_is_reported_while_the_journal_is_down(
    start: Start, trading: FakeTrading
) -> None:
    trading.verify = False
    trading.kill_switch_on = True
    trading.close_mode = "dead"
    trading.marks_fail = True

    await (await start()).result()

    assert "thiếu SL khi kill switch bật" in critical_alert(trading)


# --- code review C11: an entry accepted as `new`, then cancelled unfilled -----------------------
@pytest.mark.parametrize("halted", [False, True])
async def test_an_entry_that_died_after_its_acceptance_ends_failed(
    start: Start, trading: FakeTrading, *, halted: bool
) -> None:
    # While halted, `open` would be worse: sync would wait for a close that never happens.
    trading.verify = "invisible"
    trading.entry_dies = True
    trading.kill_switch_on = halted

    result = await (await start()).result()

    assert (result.status, result.reason) == ("failed", "order_cancelled")
    assert trading.statuses() == ["failed"]
    assert not [n for n in trading.notifications if n.severity == "critical"]
    assert trading.calls["place_entry"] == 1
