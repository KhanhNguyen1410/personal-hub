# Task 8: refresh, logout, CSRF · Những điều cần lưu ý

Code: `application/refresh.py`, `adapters/db/refresh_tokens.py`, `adapters/http/{auth,csrf}.py`, `adapters/notify/log.py`
Kiểm tra: `make test s=core` (chạy 3 lần), `make check`

## Cần lưu ý
1. **Request thua trong cuộc đua bị coi là "dùng lại"** nên huỷ cả family, kể cả token người thắng vừa nhận. Reload nhanh / hai tab ở FE sẽ bị đá ra nếu không có Web Locks (Task 11).
2. **Hết hạn không báo động**: token hết hạn (chưa dùng) → `RefreshRejected` thường, không `notify`. Chỉ token đã `used_at` mới là reuse.
3. **Replay token cũ sau khi family đã bị huỷ vẫn báo `critical`** mỗi lần (token đó có `used_at`). Chấp nhận được; nếu ồn, giới hạn ở Task 9/15.
4. **`create_app(settings, database, notifier)`**: test truyền `FakeNotifier`; mặc định `LogNotifier` (structlog `notification`). Telegram ở P3.
5. **Client test mặc định gửi `Origin`**; test CSRF gỡ header đó khi cần.
6. **`logout-all` không kiểm `Origin`** (dùng Bearer, không dùng cookie), đúng plan.
7. **Cookie trong test** truyền tay qua header `Cookie`, vì cookie có `Path=/api/core/v1/auth` nên cookie jar của httpx không gửi lại cho `/v1/auth/*` (đường đã bị strip prefix).
8. `RefreshRecord` thêm `used_at`, `revoked_at` (mặc định None); `UserRepository.bump_token_version`.

## Lệch so với plan
- `RefreshSession` nhận `refresh_ttl_seconds`; helper `start_refresh_token` dùng chung với `Login`.
- Chưa chạy lại `make smoke` ở Task này (image chưa build lại); chạy ở cuối Task 9 gộp cả hai.
