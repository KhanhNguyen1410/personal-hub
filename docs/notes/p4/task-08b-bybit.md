# Task 8b: quay lại Bybit testnet

## Dùng
- `make trading-record-fixtures`, `make trading-inspect`, `make trading-candles symbol=BTCUSDT ...`. Runbook: `docs/runbooks/trading-testnet.md`.

## Chỗ dễ vấp
- Key **testnet** khác key "Demo Trading" và key mainnet. Sai loại thì `10003`, không phải lỗi chữ ký.
- `order/create` chỉ là "đã nhận": lệnh vẫn có thể bị huỷ sau đó, nên luôn tra lại theo `orderLinkId`.
- `order/history` mặc định bỏ lệnh Cancelled/Rejected: `find_order` hỏi thêm một lần với `orderStatus`.
- `closed-pnl` chỉ nhận cửa sổ 7 ngày: adapter đi từng cửa sổ từ `since`. Đừng gọi với `since` rất xa (mỗi 7 ngày một request).
- `110072` (orderLinkId trùng) là "không rõ kết quả", không phải "bị từ chối".
- `cancel-all` gỡ cả SL/TP của vị thế đang mở; chỉ kill switch gọi, và nó đóng vị thế ngay sau.

## Giới hạn còn lại
- **Chưa chạy được gì có key:** testnet trả `10003`. Chưa có fixture private, `trading-inspect`, vòng thật.
- Các giả định sau mới dựa trên tài liệu, cần fixture thật xác nhận: `qty="0"` đóng hết trên tài khoản UTA; `110017` khi
  reduce-only trên vị thế 0; `stopLoss` nằm trên `position/list`; `closedPnl` đã trừ phí; `110043`; `totalAvailableBalance`.
- `available` là số mức tài khoản (USD), chặn trên bằng equity USDT.

## Khi có key đúng
1. `make trading-record-fixtures`, đọc diff.
2. Đổi `support/bybit_replay.py` sang `load_fixture` cho phản hồi private; thêm tên private vào
   `test_the_committed_fixtures_cover_the_public_recording`.
3. Chạy vòng thật (Task 8 Bước 3), ghi vào `progress.md`, tick Bước 1 và 4 của Task 8b.
