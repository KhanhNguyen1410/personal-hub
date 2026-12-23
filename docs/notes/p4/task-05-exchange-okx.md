# Task 5: port Exchange, FakeExchange, adapter OKX, bí mật

## Dùng
- Port: `trading.application.ports` (`MarketDataReader`, `OrderPlacer`, `PositionReader`, `Exchange`).
- `OkxExchange(OkxClient(settings, OkxCredentials()))`; lúc khởi động gọi `await exchange.ensure_net_mode()` (lỗi `PositionModeUnsupported` nếu không phải One-way).
- `FakeExchange` (tests/support): `seed_candles`, `set_price`, `fail_next_place(with_=..., after_accept=..., code=...)`, `drop_stop_loss_on_next_fill()`, `hit_stop(symbol)`.
- Lệnh CLI (`python -m trading.adapters.temporal.cli`): `record-fixtures --out DIR [--public-only]`, `inspect`.
- Replay test: `okx_replay.replay_router(respx.mock)` dựng mọi endpoint từ fixture; trả đối tượng để chỉnh trạng thái (`reject_next_with`).

## Lưu ý
- Lỗi lệnh: `OrderOutcomeUnknown` chỉ ném từ `place_entry`/`close_position`. Task 7 phải tra `find_order(clOrdId)`, không gửi lại.
- `place_entry` trả `status="new"` (không ném) nếu sàn đã nhận lệnh mà bước tra chi tiết khớp lỗi; Task 7 đối soát tiếp.
- `close_position` khi không có vị thế: `ExchangeRejected` mã `51023`.
- `cancel_all` đếm lệnh chờ và lệnh algo (SL/TP gắn kèm); không có cancel-all cho SWAP nên liệt kê rồi huỷ theo lô (20 và 10).
- `closed_pnl.order_id` là `posId` (positions-history không có `ordId`); `pnl` là `realizedPnl` (đã trừ phí và funding). Sàn chỉ giữ 3 tháng.
- SL/TP của vị thế đọc từ `orders-algo-pending` (`oco,conditional`); vị thế nhiều lệnh algo cùng symbol lấy giá trị đầu tiên khác rỗng.
- Fixture 19 file private là `docs` (viết tay), 6 file public là `recorded`. Test `every_fixture_declares_where_it_came_from` bắt thiếu `_source`.
- `trading-worker` ở profile riêng `trading-worker`; chạy bằng uid của host (mặc định 1000) vì file secret 0600. Chưa kiểm với key thật.

## Giới hạn / chưa làm
- Chưa chạy với OKX Demo thật phần private (chờ key OKX của Khánh): mã lỗi, tên trường, việc `close-position` có hiện lệnh dưới `clOrdId` hay không.
  Những giả định này nằm trong fixture `docs`; chạy `record-fixtures` rồi đọc diff.
- Mã lỗi nhập nhằng: 50026 (lỗi hệ thống) đã xếp vào "thử lại được" ngoài danh sách của plan; 51603 (lệnh không tồn tại) xử lý trong `find_order`.
- Hạn mức OKX (60 request/2 giây cho trade) chưa có bộ giới hạn tốc độ; vài request mỗi 15 phút là đủ ở P4.
- `FakeExchange` không có phí, không trượt giá, chỉ một vị thế mỗi symbol.
