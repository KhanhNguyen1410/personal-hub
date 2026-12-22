# P3 Task 4: notifications ở `core` và `FanoutNotifier`

## Đường đi của một thông báo
- Cảnh báo của chính `core` (`login_from_new_ip`, `refresh_token_reused`, `service_token_denied`, sau này
  `approval_requested`): `FanoutNotifier([DbNotifier, relay])`, `relay = FanoutNotifier([LogNotifier, TelegramNotifier?,
  extra?])`. Mọi kênh best-effort.
- Service gửi (`POST /v1/notifications`, scope `notify:send`): **ghi DB trước, lỗi DB nổi lên** (500, worker thử lại),
  rồi `relay` best-effort. Body `{event, severity="info", title, body="", approval_id?}`.
- Tiêu đề và nội dung tiếng Việt: bảng `TEMPLATES` ở `application/notifications.py`. Event không có trong bảng thì lấy
  `details.title`, `details.body`. Service **không** được gửi event trùng tên trong bảng (422 `reserved-event`), để
  không giả được cảnh báo bảo mật.
- `HUB_CORE_TELEGRAM_URL` trống → không có `TelegramNotifier` (Task 6 đặt trong compose khi bật profile `telegram`).
  `core` tự ký token `client:core` scope `telegram:send` cho mỗi lần gửi.

## Chỗ dễ sai
- `FanoutNotifier` chỉ bắt `NotifyFailed`; mỗi kênh tự đổi lỗi I/O (`httpx.HTTPError`, `SQLAlchemyError`, `OSError`,
  `TimeoutError`) thành nó. Bug thật (TypeError...) vẫn làm request lỗi: cố ý.
- "Metric" lỗi là `FanoutNotifier.failures` (Counter theo tên kênh) + log `notify_failed`; chưa có endpoint metrics.
- `create_app(notifier=...)` nay là **kênh thêm**, không thay thế DB/log; test dùng nó để đếm sự kiện.
- `X-Unread-Count` luôn đếm toàn bộ chưa đọc, không phụ thuộc `unread=` hay trang.
- `mark_read` dùng `coalesce`: đọc lần hai vẫn 204, giữ `read_at` đầu tiên.
- `LogNotifier` truyền `**details` vào structlog: key `severity`/`event` trong details sẽ đụng tham số.

## Lệch so với plan
- `TelegramNotifier(http, url, token, *, timeout_seconds)`: thêm `timeout_seconds` (plan nói timeout lấy từ settings).
- `POST` ghi DB chặt chẽ thay vì đi qua fanout best-effort.
- Thêm 422 `reserved-event`, 400 `invalid-cursor`; `paging.py` copy từ `learning` (quyết định #15).
