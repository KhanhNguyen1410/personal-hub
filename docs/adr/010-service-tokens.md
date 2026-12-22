# ADR-010: Service token bằng client credentials

- Trạng thái: chấp nhận (2026-12-22, P3 Task 3)

## Bối cảnh

Từ P3 có service gọi service: worker `learning` tạo yêu cầu duyệt và gửi thông báo, `telegram-bot` gọi API duyệt của
`core`, `core` gọi bot để gửi tin. Spec §3.4: worker không bao giờ cầm token người dùng; mỗi service có scope hẹp.
`core` đã là IdP (ADR-003) và giữ khoá ký.

## Quyết định

- **OAuth2 client credentials (RFC 6749 §4.4)** ở `POST /v1/auth/token` của `core`, xác thực client kiểu
  **`client_secret_post`** (`client_id`, `client_secret` trong form). Body form urlencoded đọc bằng `urllib.parse`
  (không thêm `python-multipart`), tối đa 4 KiB, 8 trường, mỗi tham số một lần.
- **Chỉ nội bộ:** gateway không route `/api/core/v1/auth/token` (cả `core-auth` lẫn `core-api` loại nó ra; request rơi
  xuống `landing` và nhận 404). Chỉ container trong Compose network gọi được `http://core:8000/v1/auth/token`.
- **Bảng `core.service_clients`:** `client_id`, `secret_hash` (argon2, như mật khẩu), `allowed_scopes`, `disabled_at`.
  Tạo/cập nhật bằng `python -m core.adapters.cli create-client` (`make seed-service-clients`); secret đọc từ biến môi
  trường, tối thiểu 32 ký tự. `make setup` sinh secret ngẫu nhiên vào `.env` (`HUB_SERVICE_SECRET_*`).
- **Token:** JWT như token người dùng (cùng khoá, cùng `kid`, `aud=hub-api`, TTL 15 phút), `sub = client:<client_id>`.
  Không có refresh token: hết hạn thì xin token mới bằng secret.
- **Scope:** không gửi `scope` → mọi scope được phép; xin scope ngoài danh sách → 400 `invalid_scope` (không cắt bớt).
- **Lỗi:** problem+json (§12.1) kèm trường `error` của RFC 6749 §5.2: 401 `invalid_client` (client lạ, bị tắt, sai
  secret: cùng body, client lạ vẫn chạy argon2 với hash giả), 400 `invalid_scope`, `unsupported_grant_type`,
  `invalid_request`. Mọi lần từ chối ghi audit `service_token_denied` và báo Notifier mức `warning`.
- **`core` tự ký cho mình** (`issue_service("core", {"telegram:send"})`), không gọi HTTP tới chính nó.
- **Phía client:** `hub_common.auth.ServiceTokenProvider` cache token tới khi còn < 20% TTL, một `asyncio.Lock` cho mọi
  caller; `ServiceTokenAuth` (httpx) gặp 401 thì bỏ token đó và thử lại **đúng một lần**.

## Hệ quả

- `core` khởi động lại với khoá mới: token cũ bị 401 một lần, provider lấy token mới. Không lặp vô hạn.
- Đổi secret: chạy lại `create-client` rồi khởi động lại service dùng nó; token đã cấp vẫn sống tới 15 phút.
- Endpoint không có backoff theo IP như login: chỉ mạng nội bộ gọi được. Nếu sau này mở ra ngoài thì phải thêm.
- Secret của client nằm trong env của `core` (chỉ để seed, như `HUB_DEV_PASSWORD`). Bỏ ở P6 cùng user dev.

## Phương án đã loại

- **`client_secret_basic` (header Basic):** RFC khuyên, nhưng `post` đơn giản hơn cho cả hai phía và endpoint không qua
  proxy công khai; đổi sau không ảnh hưởng ai ngoài `ServiceTokenProvider`.
- **private_key_jwt / mTLS:** an toàn hơn nhưng phải quản lý khoá cho từng service; quá nặng cho một VPS.
- **Token tĩnh dài hạn trong env:** không thu hồi được, không có scope theo lần xin, lộ là lộ mãi.
- **Dùng token của người dùng cho worker:** spec §3.4 cấm.
