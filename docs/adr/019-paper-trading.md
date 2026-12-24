# ADR-019: Trading giả lập (paper) trên giá công khai

- Trạng thái: chấp nhận (2026-12-23, P4b). Thay một phần ADR-013 và ADR-016.

## Bối cảnh

Key Bybit testnet bị sàn từ chối nhiều lần (`10003 API key is invalid`), nên P4 chưa có vòng chạy thật nào. Mục tiêu của
phần trading là học luồng (tín hiệu → risk gate → duyệt → vào lệnh → đối soát → nhật ký), không phải có tài khoản sàn.
API giá của Bybit (`GET /v5/market/*`) công khai, không cần key.

## Quyết định

- `PaperExchange` là adapter mới sau port `Exchange`. Giá đến từ `PublicMarketData`; tiền, lệnh, vị thế nằm trong
  Postgres schema `trading` (`paper_account`, `paper_leverage`, `paper_orders`, `paper_positions`).
- Mọi lần đọc hay ghi tài khoản đều **thanh toán SL/TP tới hạn trước**, bằng nến 1 phút đã đóng. `trading.sync` chạy mỗi
  phút nên không cần Schedule mới. Workflow, chiến lược, risk gate, nhật ký, kill switch không đổi.
- Không còn key, chữ ký hay đường gửi lệnh nào trong code và Compose.
- Hub vẽ biểu đồ bằng `lightweight-charts`.

## Luật mô phỏng

| Việc | Luật |
|---|---|
| Giá vào | `lastPrice` lúc đặt, cộng trượt giá bất lợi (`backtest_slippage`) |
| Từ chối lệnh vào | Đã có vị thế cùng cặp; giá khớp đã vượt SL hoặc TP; `giá × qty / leverage` > tiền khả dụng |
| Nến để quét | Nến 1 phút đã đóng, từ phút kế tiếp sau lúc vào lệnh, theo thứ tự thời gian |
| Chạm SL | Khớp tại SL; `open` đã vượt SL thì khớp tại `open` |
| Chạm TP | Khớp tại TP, kể cả khi giá nhảy qua (bi quan) |
| Chạm cả hai trong một nến | Tính SL, như backtest |
| Giờ đóng | `open_at` của nến + 1 phút |
| Đóng tay, kill switch | `lastPrice`, trượt giá bất lợi |
| Phí | `taker_fee` trên cả hai chiều, trừ một lần lúc đóng; `cash` chỉ đổi lúc đóng |
| Equity | `cash` + lãi lỗ tạm tính theo `lastPrice`; `available` = `cash` − ký quỹ đang giữ |

## Không mô phỏng

Funding, thanh lý, khớp một phần, độ sâu sổ lệnh, trượt giá ở SL/TP. Kết quả vì vậy **đẹp hơn thật**, nhất là khi giữ
lệnh qua nhiều kỳ funding.

## Hệ quả

- Phần còn lại của phút vào lệnh không được xét; phát hiện chạm mức chậm tối đa khoảng 2 phút (nến đóng + nhịp sync).
- Thiếu nến hoặc nguồn giá lỗi thì ném `ExchangeUnavailable`, không đoán; sync hỏng lâu thành cảnh báo `SyncStale`.
- Không đọc được giá hay DB **trước khi** ghi lệnh vào thì lệnh bị từ chối (`exchange_rejected:unavailable`), trade thành `failed`,
  không phải `unknown`.
- Kill switch lấy danh sách vị thế từ Postgres, không cần giá: cặp mất giá không cản việc đóng cặp còn giá.
- Giờ vào lệnh là giờ muộn hơn giữa đồng hồ máy và đồng hồ sàn. Máy chạy **nhanh** thì vài phút đầu sau khi vào lệnh không được xét.
- Sàn thiếu **vĩnh viễn** một nến 1 phút thì vị thế của cặp đó kẹt lại (không đoán nến); cách gỡ ở runbook `trading-paper.md`.
- Worker tắt lâu vẫn đóng đúng nến, vì quét tiếp từ `checked_until`.

## Đường quay lại Live

Viết adapter mới sau cùng port `Exchange` và chạy nó qua `tests/contract/`. Code đặt lệnh Bybit cũ còn trong git tại
`89d2de6` (`services/trading/src/trading/adapters/bybit/`). Khi đó ADR-016 (key là Docker secret) có hiệu lực lại.
