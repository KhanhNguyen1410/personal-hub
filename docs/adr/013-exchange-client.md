# ADR-013: Client OKX tự viết trên httpx, ba port nhỏ, hai adapter dùng chung contract test

- Trạng thái: chấp nhận (2026-12-22, P4 Task 5)

## Bối cảnh

P4 cần nói chuyện với một sàn (OKX Demo Trading) để đặt lệnh có stop-loss, đọc vị thế và đối soát. Ban đầu chọn Bybit,
nhưng tài khoản bị chặn theo khu vực nên spec v1.8 đổi sang OKX. Thư viện có sẵn (`pybit`, SDK của OKX) kéo theo
`requests` đồng bộ hoặc số `float`, trong khi plan cấm thêm dependency và cấm `float` cho tiền.

## Quyết định

- **Tự viết** adapter trên `httpx` (đã có): `okx/client.py` (HTTP + chữ ký), `okx/exchange.py` (ba port), `okx/errors.py`
  (phân loại lỗi), `okx/parsing.py` (nến, instrument), `okx/signing.py` (HMAC-SHA256 + Base64). Không thêm dependency.
- **Ba port nhỏ** trong `application/ports.py` (ISP): `MarketDataReader`, `OrderPlacer`, `PositionReader`; `Exchange` gộp cả ba.
  Use case chỉ xin phần nó dùng.
- **Hai adapter, một hợp đồng:** `FakeExchange` (bộ nhớ, cho test workflow) và `OkxExchange` (phát lại JSON bằng `respx`)
  chạy chung `tests/contract/`. Đổi hành vi của một bên mà bên kia không theo thì test đỏ (LSP).
- **Phân loại lỗi để workflow biết phải làm gì:** `ExchangeUnavailable` (thử lại được), `ExchangeRejected` (không thử lại),
  `ExchangeAuthFailed` (báo động), `OrderOutcomeUnknown` (**chỉ** đặt lệnh và đóng vị thế: request đã đi mà không biết kết quả).
  Từ lúc request rời máy, mọi lỗi "thử lại được" của lệnh đều thành `OrderOutcomeUnknown`, kể cả `ConnectError`
  (không đoán là chưa gửi). Người gọi tra theo `clOrdId`, không bao giờ gửi lại.
- **Lệnh đã nhận thì không báo lỗi:** sau khi sàn trả `sCode=0`, tra chi tiết khớp lỗi thì vẫn trả `PlacedOrder(status="new")`.
- **Đơn vị:** domain dùng coin; adapter đổi contract ↔ coin bằng `ctVal` đọc từ `public/instruments` (cache theo symbol),
  qua một hàm duy nhất `parse_instrument`. `clOrdId` ≤ 32 ký tự chữ-số, kiểm trước khi gửi.
- **Fixture:** public ghi thật (`record-fixtures --public-only`), private viết tay từ tài liệu OKX khi chưa có key; mỗi file
  có `_source` (`recorded` hoặc `docs`) để biết file nào đã được sàn xác nhận. Lệnh ghi từ chối lưu nếu thấy key/secret/
  passphrase hoặc chuỗi giống chữ ký.

## Hệ quả

- Tự lo chữ ký, giờ, phân trang, giới hạn tốc độ; đổi lại không phụ thuộc SDK và `Decimal` đi suốt đường.
- Fixture `docs` có thể lệch sàn thật (tên trường, mã lỗi). Khi có key, chạy lại `record-fixtures` và xem diff trước khi tin.
- `FakeExchange` đơn giản hơn sàn (không phí, một vị thế mỗi symbol); chỉ dùng để thử workflow, không để ước lượng PnL.
