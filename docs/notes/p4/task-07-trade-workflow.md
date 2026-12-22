# Task 7: `TradeWorkflow`, activity, duyệt, đặt lệnh, đối soát

## Dùng
- Workflow: `trading.adapters.temporal.workflows.TradeWorkflow.run(TradeInput(signal=SignalDTO, approval_ttl_seconds=600))`
  → `TradeResult(trade_id, status, reason)`; task queue `trading`; ID `trade_workflow_id(signal)` =
  `trading.trade.<SYMBOL>.<strategy>.<candle-open epoch>`. **Task 8 (scan)** truyền `approval_ttl_seconds` từ `TradingSettings`.
- Activity: `TradeActivities` (`adapters/temporal/activities.py`), dựng bằng `bootstrap.trade_activities(exchange=, engine=, settings=)`.
  Worker (Task 8) đăng ký: `prepare_trade, recheck_and_size, set_leverage, place_entry, reconcile_entry, verify_stop_loss,
  emergency_close, reconcile_close, mark_open, mark_unknown, mark_failed, mark_declined, mark_cancelled` + `ApprovalActivities`
  (`create/read/expire_approval`, `send_notification`).
- Use case: `application/trade.py` (`PrepareTrade`, `RecheckAndSize`, `SetLeverage`, `PlaceEntry`, `ReconcileOrder`, `VerifyStopLoss`,
  `CloseNow`, `RecordOutcome`, gom trong `TradeUseCases`). Phần thuần: `domain/trade.py` (`entry_client_order_id`, `close_client_order_id`,
  `entry_title`, `order_landed`).
- Journal: thêm `TradeJournal.record_event` (event không đổi trạng thái: `risk`, `approval`, `recheck`, `order`). Port mới
  `RiskContextReader` (phần `context` của `RiskStateStore`).
- Migration `0003_seed_halt_state`: dòng `halt_state (1, false)`, `ON CONFLICT DO NOTHING`; downgrade giữ dòng.
  Helper test `trading_db.reset_trading_tables` TRUNCATE rồi gieo lại dòng này; fixture `postgres` chuyển lên `tests/conftest.py`.

## Event của một lệnh mở bình thường
`signal, risk, approval, recheck, order (state=sending), order (status=filled), stop_loss_verified`.

## Lưu ý
- Kết quả và lý do: bị chặn lần 1 → `rejected_by_risk`; không duyệt → `declined` (`rejected`/`expired`/`approval_failed`);
  lần 2 → `cancelled_stale` (`stale_price`, `stop_already_hit`, `recheck_failed`) hoặc `rejected_by_risk` (`halted`, giới hạn ngày, `position_open`...);
  sàn từ chối → `failed` (`exchange_rejected:<code>`); không tra được → `unknown` (`order_not_found`, `position_not_visible`, `stop_loss_missing`).
- `unknown` vẫn là trạng thái sống: cặp tiền bị giữ tới khi sync (Task 8) hoặc người chuyển sang `open/closed`.
- Ngân sách tra lệnh: `HTTP_CALL` (5 lần, ~15 s) trong `schedule_to_close` 2 phút: sàn chết lâu hơn ~15 s thì lệnh thành `unknown` sớm
  (an toàn: không gửi lại, người xem và sync giải quyết).
- `approval_id` chưa ghi vào trade: `request_approval` của P3 chỉ trả outcome.

## Giới hạn còn lại
- Kill switch bật SAU khi lệnh đã `placing` (giữa transition và lúc request tới sàn): lệnh vẫn có thể vào. `KillSwitchWorkflow` (Task 8)
  phải huỷ/đóng cả lệnh đang `placing` (đóng theo symbol sau `cancel_all`).
- Chưa chạy với OKX thật (không có key); chỉ `FakeExchange` + time-skipping. History thật để replay thu ở Task 10.
- `recheck_and_size` ghi event trước rồi chuyển trạng thái; nếu activity lỗi sau khi đã chuyển, retry gặp `InvalidTransition` và workflow fail (hiếm).
