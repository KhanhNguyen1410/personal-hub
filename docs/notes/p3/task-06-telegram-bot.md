# P3 Task 6: service `telegram-bot`

## Cách chạy
1. Khánh tạo bot bằng BotFather, ghi vào `.env`: `HUB_TELEGRAM_BOT_TOKEN=<token>`, `HUB_TELEGRAM_CHAT_ID=<id chat với
   bot>` (lấy id: nhắn `/start` cho bot rồi mở `https://api.telegram.org/bot<token>/getUpdates`, trường `chat.id`).
2. `make build`, `make up profile="web learning engine telegram"`, `make seed-service-clients`.
3. `make telegram-smoke` → tin nhắn có hai nút tới Telegram; bấm Duyệt → tin đổi thành "… → Đã duyệt".
4. `make telegram-smoke id=<uuid in ra ở bước 3>` → tin thứ hai cho cùng approval; bấm → "Đã xử lý trước đó".

## Chỗ `/new-service` không khớp với service không DB (đã sửa skill)
- Không có `alembic.ini`, `migrations/`, `<svc>-migrate`, role DB, `HUB_DB_*`; Dockerfile chung tự bỏ qua.
- Không có `manifest.py`, mục menu, route Traefik, `registry.yaml` (không phải service có UI).
- `test_health`: check là `polling`, không phải `database`; test ready dùng Bot API giả nên nằm ở `integration`.
- Không có test smoke qua gateway (không có route); smoke thật là `make telegram-smoke`, thủ công.
- `pythonpath`/`mypy_path` vẫn cần `tests/support`; `.importlinter` vẫn cần layers, domain thuần, independence.

## Chỗ dễ sai
- `ASGITransport` không chạy lifespan: test integration mở `app.router.lifespan_context(app)` để polling chạy thật.
- Fixture đặt trạng thái Bot API giả phải chạy **trước** `api` (`usefixtures` đứng trước tham số).
- `date: 0` trong tin nhắn giả biến nó thành `InaccessibleMessage`.
- DNS của tên service không tồn tại trong Compose mất ~8 s (đo trong container `core`).

## Lệch so với plan
- `Polling` là task thường + readiness check, không `TaskGroup` (TaskGroup huỷ cả web app khi polling chết).
- `bot_token` bắt buộc khác rỗng (compose truyền chuỗi rỗng khi `.env` thiếu).
- `make telegram-smoke` chạy lệnh mới `core.adapters.cli request-approval` trong container `core` (worker chưa có ở
  Task 6; endpoint token không ra host).
- `HUB_CORE_TELEGRAM_URL` do `make up` đặt theo profile thay vì cố định trong compose.
- Smoke thật với Telegram: chạy 2026-12-22 sau Task 10, bằng chứng trong `progress.md`.
- `make telegram-smoke` dùng TTL 120 s: hơi ngắn nếu người bấm không mở Telegram ngay; lần thử thật phải gửi lại với TTL 600 s.
