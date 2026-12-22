# core

## Việc của service
Đăng nhập, cấp access token (JWT, ký bằng khoá riêng) và refresh token, JWKS, registry các service.
Cấp service token cho service khác (client credentials, `POST /v1/auth/token`, chỉ nội bộ, ADR-010).
Giữ thông báo của Hub (`core.notifications`) và gửi cảnh báo qua `FanoutNotifier` (DB, log, Telegram).
Giữ yêu cầu duyệt (`core.approvals`, ADR-012) và là service duy nhất gửi signal `approval_decided`.
Là service duy nhất giữ khoá ký; service khác chỉ verify bằng `JWKSClient`.

## Bản đồ file
- `domain/`: `users.py` (entity), `clients.py` (service client, `grant_scopes`), `backoff.py` (luật backoff thuần), `errors.py` (cây `CoreError`).
- `application/`: `ports.py` (mọi Protocol), `login.py`, `refresh.py`, `client_credentials.py`, `registry.py`.
- `adapters/db/`: repository SQL (`refresh_tokens.py`, `login_attempts.py`, `users.py`, `service_clients.py`, `audit.py`).
- `adapters/http/`: `auth.py` (login/refresh/logout, `client_ip`), `token.py` (client credentials), `notifications.py`, `approvals.py`, `me.py`, `wellknown.py` (JWKS).
- `adapters/notify/`: `db.py`, `telegram.py`, `fanout.py`, `log.py` (kênh của Notifier).
- `adapters/temporal/signals.py`: `TemporalApprovalSignaler` (kết nối lười, 3 lần, không ném).
- `bootstrap.py` ráp object cụ thể; `settings.py` đọc env `HUB_CORE_*`.
- Test: `tests/unit` (fake ở `tests/support/core_fakes.py`), `tests/integration` (Postgres thật).

## Lệnh riêng
- `make test s=core`: unit và integration (cần Docker).
- `make seed-dev-user`: tạo hoặc đặt lại user dev (cần `make up` trước).
- `make seed-service-clients`: đăng ký `learning-worker`, `telegram-bot` với secret trong `.env` (`make setup` sinh).
- `make smoke`: chạy trên stack đang chạy; `make rotate-keys`: xoay khoá ký.
- `make telegram-smoke` = CLI `request-approval` (tạo approval thử; không có Telegram thì chỉ lưu vào Hub, e2e dùng).
- Migration: `services/core/migrations`, chạy qua `make db-provision`.

## Bất biến không được phá
- Refresh token chỉ lưu **hash** (SHA-256), không bao giờ lưu token gốc.
- `RefreshTokenRepository.consume` là **một** câu `UPDATE ... RETURNING`: chỉ một request đồng thời thắng.
- `LoginAttempts.reserve` chạy **trước** argon2 và ghi trước một lần thất bại; không đếm sau.
- Sai username và sai mật khẩu không phân biệt được (cùng lỗi, cùng thời gian: user lạ vẫn chạy argon2 với hash giả).
- `repr` không lộ hash: `User.password_hash`, `ServiceClient.secret_hash` có `repr=False`.
- Client lạ, bị tắt, sai secret: cùng 401 `invalid_client`, client lạ vẫn chạy argon2 với hash giả.
- Approval: quyết định/hết hạn là MỘT câu `UPDATE ... WHERE status='pending'`; commit rồi mới signal.
- Gateway không route `/api/core/v1/auth/token`; router core mới cũng phải loại nó ra.

## Chỗ dễ sai
- Đừng giữ khoá dòng qua argon2: pool chỉ 7 connection, thành đường DoS.
- Tách `INSERT DO NOTHING` rồi `SELECT FOR UPDATE` để lại khe cho `clear` xoá dòng giữa chừng → 500.
- Refresh vừa dùng quay lại trong `REUSE_GRACE` (5 s) là 401 thường, không huỷ family; sau đó mới là reuse.
- IP lấy từ `client_ip`; Traefik ghi đè `X-Forwarded-For`, đừng tin header từ client.
- `bootstrap.py` là chỗ duy nhất tạo object cụ thể; router không import adapter DB.
