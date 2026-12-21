# P2 Task 8: smoke G2 và e2e

## Quyết định
- **Smoke dùng `docker compose` thật** (`stop core`, `restart learning`, `up -d --wait --no-deps`), cùng kiểu `test_core_container.py`. `--no-deps` để không đụng
  `postgres`, job migrate. `finally` luôn `start_and_wait("core")`: test đỏ không được để lại stack gãy cho test sau.
- **Hai smoke, hai tình huống**: ấm (đã nạp JWKS, `core` chết, token cũ vẫn dùng, ghi được) và nguội (restart `learning` khi `core` chết: 503 `auth-keys-unavailable`, rồi 200 trong ≤ 10 s sau khi `core` lên).
- **e2e**: dữ liệu có tiêu đề duy nhất, mỗi test tự xoá; mọi `confirm` được chấp nhận. Tài liệu dùng `setInputFiles` với `buffer` nên không cần file tạm.
- **`reload(page)` trong `support.ts`**: reload, nếu menu không hiện thì đăng nhập lại và quay về URL cũ.
- **Không sửa `ci.yml`**: đã có profile `learning`, `make smoke`, `make e2e-up`, `make e2e`, `timeout-minutes: 25`.

## Chỗ dễ sai (đã gặp)
- Phá stale-if-error chưa đủ: chỉ `ttl_seconds=0` thì test vẫn xanh (refresh bị chặn bởi `min_refresh_interval_seconds=30`). Phải bỏ cả hai và xoá `_keys` khi refresh lỗi.
- `refresh` 429 trong e2e: SPA xoá cờ phiên, nên reload tiếp không thử refresh nữa và trang về màn đăng nhập. Chờ `Retry-After` không cứu được; phải đăng nhập lại.
- Smoke dừng `core` nên chạy tuần tự; `make smoke` đã chạy tuần tự, đừng thêm `-n`/xdist.

## Giới hạn
- **CI chưa chạy**: chưa push (merge một lần cuối phase), nên chưa có thời gian job và chưa biết `compose stop/restart` hoạt động trên runner. Làm ở Task 9.
- Smoke nguội phụ thuộc `HUB_AUTH_*` cold retry 1 s của `JWKSClient`; nếu đổi hằng số đó thì cửa sổ 10 s có thể cần chỉnh.
- Lỗi SPA ngoài phạm vi: `refresh` 429 đăng xuất người dùng (xem `progress.md`).

## Đỏ trước, xanh sau
- Smoke: `KeyError: 'id'` khi phá stale-if-error; sau hoàn tác `25 passed`.
- e2e: `element(s) not found` (về màn đăng nhập sau reload, `refresh` 429); sau helper `reload`: `11 passed` hai lần.
