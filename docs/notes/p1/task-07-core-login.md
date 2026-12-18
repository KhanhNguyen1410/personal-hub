# Task 7: `core` đăng nhập · Những điều cần lưu ý

Code: `services/core/src/core/{domain,application,adapters}` · Migration `0002_auth.py`
Kiểm tra: `make check`, `make up`, `make seed-dev-user`, `make smoke`

## Cần lưu ý
1. **`create_app` đọc khoá ngay khi khởi động** (`load_keyring`). Thư mục khoá rỗng thì app không lên. Test dựng app
   phải `rotate(tmp_path)` trước. `make up` tự chạy `ensure-keys`; nếu chạy compose tay thì chạy `make dev-keys` trước.
2. **File khoá mode 0644** (xem ADR-003): container chạy uid 10001, chủ file trên host là uid của bạn. `var/keys/` đã
   git ignore và bị deny `Read` với Claude; nên `ls var/keys` cũng bị chặn.
3. **Cookie tự ghép chuỗi** (`refresh_cookie`): `Response.set_cookie` của Starlette ghi `SameSite=strict` chữ thường.
   Task 8 dùng lại hàm này để xoá cookie (`max_age=0`).
4. **argon2 chạy trong `asyncio.to_thread`**; `hash_blocking` chỉ dùng lúc khởi động (hash giả) vì lúc đó chưa chắc
   có event loop đang chạy (`asyncio.run` bị cấm trong loop).
5. **`LoginBlocked`, `RefreshRejected`, `RefreshReused` đã khai báo** nhưng chưa dùng (Task 8–9).
6. **Mỗi bước ghi DB là một transaction riêng** (thêm refresh token, ghi audit). Login thất bại giữa chừng có thể để
   lại refresh token chưa trả cho client; nó không dùng được và tự hết hạn.
7. **Audit chấp nhận IP không hợp lệ** (lưu NULL) thay vì làm hỏng đăng nhập.
8. **Fake và hằng số test dùng chung** nằm ở `services/core/tests/support/` (đã thêm vào `pythonpath` pytest và
   `mypy_path`), vì `--import-mode=importlib` không cho import chéo giữa các file test.
9. **Contract import-linter** đã thêm `hub_common.auth` và `hub_common.testing` (Task 6 chưa thêm).
10. Smoke test đọc `HUB_DEV_USERNAME`/`HUB_DEV_PASSWORD` từ env, mặc định đúng giá trị `.env.example`.

## Lệch so với plan
- Không có `adapters/http/deps.py`: router được dựng bằng hàm nhận use case (`build_*_router`), cùng kiểu với
  `build_health_router`; không cần `Depends` thêm.
- Thêm `adapters/passwords.py`, `adapters/keys/issuer.py` (plan không liệt kê).
- `create_user(engine, NewUser, passwords)` thay vì nhiều tham số (giới hạn 4 tham số).
- `Login` nhận `policy=LoginPolicy(refresh_ttl_seconds, dummy_hash)` thay cho `settings`.
- `PasswordVerifier.verify` và `.hash` là `async`; `UserRepository` thêm `update_password_hash`.
