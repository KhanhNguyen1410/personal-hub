# Task 9: trang Giao dịch trên Hub và `/kill` trên Telegram

## Dùng
- Hub: **Nhật ký lệnh** (`/hub/trading/journal`), **Tài khoản** (`/hub/trading/account`, có nút kill switch).
- Telegram: `/kill` → bấm "Xác nhận kill switch" trong 60 s. Cần profile `trading` chạy cùng `telegram`.
- Sau khi cập nhật code: `make seed-service-clients` một lần nếu client `telegram-bot` chưa có `trading:kill`.

## Chỗ dễ vấp
- Bật lại bị 409 theo thứ tự: chưa halted → chưa có snapshot sau lúc halt → còn vị thế → còn lệnh
  `placing/open/unknown`. Hub ghi lý do của điều kiện đầu tiên chưa đạt. Snapshot do `trading.sync`
  lưu, nên không có worker (hoặc key sai) thì không bao giờ bật lại được.
- 503 khi bật kill switch nghĩa là **đã chặn lệnh mới**, chỉ workflow đóng vị thế chưa chạy: bấm lại.
- Bot chờ `trading` 15 s (dài hơn 10 s `trading` chờ Temporal) để còn nhận được câu 503 đó.
- Bot không khai `HUB_SERVICE_CLIENT_SCOPES`, nên token mang mọi scope đã seed (cả `trading:kill`).
  Khai danh sách cố định thì client chưa seed lại sẽ không xin được token, mất luôn nút Duyệt.
- Số trên Hub là chuỗi của API, chỉ cắt số 0 thừa và dời dấu chấm để ra phần trăm (cắt, không làm tròn).

## Giới hạn còn lại
- **Chưa thử thật:** `/kill` từ điện thoại (chờ bot token mới) và đóng vị thế rồi bật lại từ Hub (chờ key
  Bybit testnet hợp lệ).
- Nonce nằm trong bộ nhớ: bot restart thì nút cũ báo "Hết hạn".
- Nhật ký ghim tối đa một trang (50) lệnh `unknown` lên đầu.
- Trang tài khoản không tự cảnh báo khi snapshot cũ; chỉ ghi giờ đối soát.
