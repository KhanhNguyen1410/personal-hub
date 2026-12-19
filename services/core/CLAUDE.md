# core

## Việc của service
Đăng nhập, cấp access token (JWT, ký bằng khoá riêng) và refresh token, JWKS, registry các service.
Là service duy nhất giữ khoá ký; service khác chỉ verify bằng `JWKSClient`.

## Bản đồ file
- `domain/`: `users.py` (entity), `backoff.py` (luật backoff thuần), `errors.py` (cây `CoreError`).
- `application/`: `ports.py` (mọi Protocol), `login.py`, `refresh.py`, `registry.py` (use case).
- `adapters/db/`: repository SQL (`refresh_tokens.py`, `login_attempts.py`, `users.py`, `audit.py`).
- `adapters/http/`: `auth.py` (login/refresh/logout, `client_ip`), `me.py`, `health.py`, `wellknown.py` (JWKS).
- `bootstrap.py` ráp object cụ thể; `settings.py` đọc env `HUB_CORE_*`.
- Test: `tests/unit` (fake ở `tests/support/core_fakes.py`), `tests/integration` (Postgres thật).

## Lệnh riêng
- `make test s=core`: unit và integration (cần Docker).
- `make seed-dev-user`: tạo hoặc đặt lại user dev (cần `make up` trước).
- `make smoke`: chạy trên stack đang chạy; `make rotate-keys`: xoay khoá ký.
- Migration: `services/core/migrations`, chạy qua `make db-provision`.

## Bất biến không được phá
- Refresh token chỉ lưu **hash** (SHA-256), không bao giờ lưu token gốc.
- `RefreshTokenRepository.consume` là **một** câu `UPDATE ... RETURNING`: chỉ một request đồng thời thắng.
- `LoginAttempts.reserve` chạy **trước** argon2 và ghi trước một lần thất bại; không đếm sau.
- Sai username và sai mật khẩu không phân biệt được (cùng lỗi, cùng thời gian: user lạ vẫn chạy argon2 với hash giả).
- `repr` không lộ hash: `User.password_hash` có `repr=False`.

## Chỗ dễ sai
- Đừng giữ khoá dòng qua argon2: pool chỉ 7 connection, thành đường DoS.
- Tách `INSERT DO NOTHING` rồi `SELECT FOR UPDATE` để lại khe cho `clear` xoá dòng giữa chừng → 500.
- Refresh vừa dùng quay lại trong `REUSE_GRACE` (5 s) là 401 thường, không huỷ family; sau đó mới là reuse.
- IP lấy từ `client_ip`; Traefik ghi đè `X-Forwarded-For`, đừng tin header từ client.
- `bootstrap.py` là chỗ duy nhất tạo object cụ thể; router không import adapter DB.
