# ADR-013: Client Bybit tự viết trên httpx, ba port nhỏ, hai adapter dùng chung contract test

- Trạng thái: chấp nhận (2026-12-22, P4 Task 5); đổi sàn ở Task 8b
- Được thay một phần bởi [ADR-019](019-paper-trading.md) (2026-12-23): port, phân loại lỗi và `parsing` giữ nguyên; phần đặt lệnh, chữ ký bị xoá.

## Lịch sử chọn sàn

1. **Bybit testnet** (spec v1.7): lựa chọn đầu; Task 1 và 4 viết theo Bybit.
2. **OKX Demo** (spec v1.8, Task 4b–8): tài khoản Bybit không tạo được.
3. **Bybit testnet** (spec v1.9, Task 8b): đã có key testnet. Adapter OKX bị xoá; port, domain và workflow không đổi,
   đúng như mục đích của ba port nhỏ.

## Bối cảnh

P4 cần nói chuyện với một sàn (Bybit testnet, API v5) để đặt lệnh có stop-loss, đọc vị thế và đối soát. Thư viện có sẵn
(`pybit`) kéo theo `requests` đồng bộ, trong khi plan cấm thêm dependency và cấm `float` cho tiền.

## Quyết định

- **Tự viết** adapter trên `httpx` (đã có): `bybit/client.py` (HTTP + chữ ký), `bybit/exchange.py` (ba port),
  `bybit/errors.py` (phân loại `retCode`), `bybit/parsing.py`, `bybit/signing.py` (HMAC-SHA256 hex). Không thêm dependency.
- **Ba port nhỏ** trong `application/ports.py` (ISP): `MarketDataReader`, `OrderPlacer`, `PositionReader`; `Exchange` gộp cả ba.
- **Hai adapter, một hợp đồng:** `FakeExchange` và `BybitExchange` (phát lại bằng `respx`) chạy chung `tests/contract/`.
- **Phân loại lỗi:** `ExchangeUnavailable` (thử lại được), `ExchangeRejected` (không thử lại), `ExchangeAuthFailed` (báo động),
  `OrderOutcomeUnknown` (**chỉ** đặt lệnh và đóng vị thế). Từ lúc request rời máy, mọi lỗi "thử lại được" của lệnh đều thành
  `OrderOutcomeUnknown`, kể cả `ConnectError` và `110072` (orderLinkId đã dùng). Người gọi tra theo `clOrdId`, không gửi lại.
- **`order/create` là bất đồng bộ:** trả lời chỉ là "đã nhận", nên tra `order/realtime` rồi `order/history`; tra lỗi thì vẫn
  trả `PlacedOrder(status="new")`.
- **Đóng vị thế:** `qty="0"` + `reduceOnly` + `closeOnTrigger` (tài liệu v5) sau khi đọc vị thế để biết chiều. Không có vị thế
  thì không gửi gì, ném `ExchangeRejected(code=NO_POSITION_CODE)`. `reduceOnly` bảo đảm không bao giờ mở vị thế mới. Lần đọc
  trước khi gửi được thử tối đa 3 lần (chưa gửi gì nên thử lại vô hại; final review S2).
- **2xx không phải phong bì Bybit** (thiếu `retCode`) là `ExchangeUnavailable`, nên lệnh thành `OrderOutcomeUnknown`, không
  phải `failed` (final review S4). Số JSON đọc bằng `parse_float=Decimal`.
- **`cancel_all`:** `order/cancel-all` (USDT linear, gồm cả TP/SL), rồi liệt kê lại; còn lệnh hoặc `success != "1"` thì ném lỗi.
- **Fixture:** chỉ ghi thật từ testnet (`record-fixtures`); không lưu nếu thấy key/secret hoặc chuỗi giống chữ ký.

## Hệ quả

- Tự lo chữ ký, giờ, phân trang (closed-pnl tối đa 7 ngày mỗi truy vấn); đổi lại `Decimal` đi suốt đường.
- Phản hồi private dùng trong test hiện viết tay từ tài liệu (testnet từ chối key, 10003); chưa được sàn xác nhận.
- `FakeExchange` đơn giản hơn sàn; chỉ dùng để thử workflow, không để ước lượng PnL.
