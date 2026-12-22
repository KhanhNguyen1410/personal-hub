# Task 6: nhật ký DB, trạng thái risk, API trading, kill switch phía API

## Dùng
- Port (`application/ports.py`): `TradeJournal` (ghi), `TradeReader` (đọc cho API), `RiskStateStore`, `SnapshotStore`, `KillSwitchStarter`.
  Adapter: `adapters/db/{trades,risk_state,snapshots}.py` (`SqlTradeJournal`, `SqlTradeReader`, `SqlRiskStateStore`, `SqlSnapshotStore`), chỉ `bootstrap.py` tạo.
- Lệnh vào: `open_signal` (tạo `awaiting_approval`, hoặc `Rejected(position_open)`), rồi `transition(...)` cho mọi bước sau.
  `transition` sang `placing` tự đóng dấu `opened_at = now` nếu không truyền: ngày tính `trades_today` lấy theo mốc này (ngày nghiệp vụ VN).
- `RiskStateStore.context(equity, day, open_symbols)` ghi `start_equity` lần đầu trong ngày. Task 7 gọi nó cả hai lần của risk gate (lần 2 là lần quyết định).
- API: `GET /v1/trades`, `/v1/trades/{id}`, `/v1/account`, `POST /v1/kill-switch` (`trading:kill`), `POST /v1/kill-switch/release` (`trading:execute`).
- `create_app(..., kill_switch_starter=...)`: test truyền `FakeKillSwitchStarter`; mặc định `UnavailableKillSwitchStarter`.

## Lưu ý
- **Task 8 phải thay `UnavailableKillSwitchStarter`** bằng starter Temporal (workflow ID `trading.kill-switch.<halt_id>`, ID trùng = đã chạy). Tới lúc đó `POST /kill-switch` luôn trả 503 nhưng `halted` đã ghi (an toàn).
- **Release (Khánh chốt 22/12/2026):** 409 trừ khi (1) có snapshot `taken_at > halted_at`, (2) snapshot đó không còn vị thế, (3) không có lệnh `placing/open/unknown`. Slug và mã (trong `detail`): `no-snapshot-after-halt`/`no_snapshot_after_halt`, `positions-still-open`/`positions_still_open`, `trades-still-live`/`trades_still_live`; thêm `not-halted`. Kiểm tra theo đúng thứ tự đó, trong một giao dịch với khoá dòng `halt_state`. **Task 8 (sync) phải gọi `SnapshotStore.save` mỗi phút**, nếu không không thể release; FE (Task 9) hiện lý do và `snapshot_at`.
- `TradeFields` có thêm `stop_loss`, `take_profit` (ngoài danh sách của brief) để Task 7 ghi mức đã làm tròn lên lưới tick.
- `client_order_id` để trống lúc `open_signal`; Task 7 gán `trade_id.hex` khi chuyển sang `placing` (unique index chặn trùng).
- `InvalidTransition`, `TradeNotFound`... nằm ở `domain/errors.py` (cây lỗi một chỗ), không ở `journal.py`.
- Số tiền ra JSON là chuỗi phẳng qua `plain()`; không dùng `str(Decimal)` cho dữ liệu đọc từ Postgres.

## Giới hạn còn lại
- Chưa có workflow nào ghi vào journal (Task 7); chưa có sync ghi snapshot (Task 8); `/account` luôn `snapshot_at: null` tới lúc đó.
- Channel kill switch: `client:telegram-bot` → `telegram`, mọi subject khác → `hub` (core dùng UUID cho user, không phải `user:*` như plan).
- Phân trang theo `(created_at, id)`; `created_at` là `now` do người gọi truyền vào, nên đồng hồ lệch giữa worker và API làm thứ tự "mới nhất" lệch theo.

## Vòng sửa 3
- `transition(→placing)` đọc `halt_state` (`FOR SHARE`) trong cùng giao dịch, trước khoá dòng lệnh; halted thì ném `TradingHalted`. **Task 7** bắt lỗi này và chuyển lệnh sang `rejected_by_risk` (lý do `halted`): plan không có trạng thái `cancelled_halted`. Thứ tự khoá chung: `halt_state` rồi `trades`/`account_snapshot`.
- `SnapshotStore.save` giữ snapshot mới hơn (`taken_at` cũ hơn không ghi đè). `halt()` sau release đóng dấu `halted_at = GREATEST(now, released_at)`.
