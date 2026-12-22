# ADR-011: Telegram qua một service riêng, aiogram, long polling

- Trạng thái: chấp nhận (2026-12-22, P3 Task 6)

## Bối cảnh

Spec §4: `telegram-bot` gửi thông báo và yêu cầu duyệt, nhận quyết định. Chỉ một người dùng, một chat. Local không có
URL public. Repo dùng `httpx` 0.29 và pydantic 2.14.

## Quyết định

- **Service riêng `telegram-bot`**, là nơi **duy nhất** giữ bot token. `core` nhờ bot gửi qua `POST /v1/messages`
  (scope `telegram:send`, token `client:core` do `core` tự ký). Bot gọi API duyệt của `core` bằng client credentials
  (`telegram-bot`: `approval:read approval:decide`).
- **aiogram 3.34** (async thuần). Không dùng `python-telegram-bot` 22.8 vì nó đòi `httpx<0.29`.
- **Long polling**, không webhook: local không có URL public, không phải mở route vào từ Internet. Xét lại ở P6.
- **Một tiến trình:** FastAPI (`/health/*`, `/v1/messages`) và `Dispatcher.start_polling` chạy như một task trong
  lifespan. Polling kết thúc thì `/health/ready` trả 503 (không huỷ web app, nên không dùng `TaskGroup`).
- **Chỉ chat của chủ** (`HUB_TELEGRAM_CHAT_ID`): update từ chat khác bị log rồi bỏ qua, không gọi `core`.
- `callback_data` = `ap:<uuid 32 hex>:<a|r>` (38 byte < 64). Dữ liệu khác dạng → "Nút không hợp lệ".
- Bấm xong (kể cả "đã xử lý", "hết hạn") thì sửa tin gốc: bỏ nút, thêm dòng kết quả. `core` bận thì giữ nút để bấm lại.
- Profile Compose `telegram`, `mem_limit: 160m` (đo 118 MiB khi rảnh, P3 Task 9), không publish cổng. CI không bật profile này.

## Hệ quả

- `core` gửi Telegram chỉ khi `HUB_CORE_TELEGRAM_URL` có giá trị; `make up` đặt nó khi profile có `telegram`.
- ⚠️ aiogram chặn `pydantic<2.15`, `aiohttp<3.15`: nâng pydantic toàn repo phải chờ aiogram.
- Bot chết: thông báo chỉ còn bản trong Hub (Notifier best-effort); duyệt vẫn làm được từ Hub.

## Phương án đã loại

- **`python-telegram-bot` 22.8:** xung đột `httpx<0.29`.
- **Webhook:** cần URL public và TLS tới bot; thêm một route vào từ Internet.
- **Gửi Telegram thẳng từ `core`:** bot token nằm ở hai nơi; `core` (IdP) thêm một phụ thuộc ra Internet.
