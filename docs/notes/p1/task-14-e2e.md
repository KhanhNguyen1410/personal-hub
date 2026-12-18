# Task 14: E2E Playwright và CI · Những điều cần lưu ý

Code: `web/playwright.config.ts`, `web/e2e/{support,auth.spec,registry.spec,landing.spec}.ts`, `.github/workflows/ci.yml`
Kiểm tra: `make e2e-up && make seed-dev-user && make e2e`

## Cần lưu ý
1. **E2E phát hiện lỗi thật: `core` bị OOM kill** (`mem_limit: 160m`; argon2id dùng 64 MiB mỗi lần hash). Đã nâng `core` lên `256m` (comment WATCH trong compose). Smoke test không bắt được vì chỉ đăng nhập lẻ tẻ.
2. **Cả bộ e2e dùng chung một IP**, và gateway giới hạn `/api/core/v1/auth` 30 req/phút (burst 10); login + refresh của vài test là đủ chạm ngưỡng. Helper `login()` chờ theo "Thử lại sau N giây" rồi bấm lại (như người dùng). Không nới giới hạn của gateway cho test.
3. **Test `unavailable` cần `test.setTimeout(75_000)`**: timeout mặc định 30 s của Playwright phải chứa cả login, chờ `available` (core có thể còn cache `unavailable` của lần khởi động, tối đa ~25 s) và chờ `unavailable` (tối đa ~27 s).
4. **`afterAll` luôn `start demo`** để các lần chạy sau (và `make e2e-up` lần sau) bắt đầu từ trạng thái sạch.
5. **Lệnh `docker compose` chạy với `cwd: ".."`** (gốc repo) vì Playwright chạy trong `web/`; cần `--profile e2e` thì `stop/start demo` mới nhận service.
6. **Vitest phải loại `e2e/`** (`include: tests/**`), nếu không nó nhặt `*.spec.ts` của Playwright.
7. **Đã thêm test hai tab reload cùng lúc** (Review Focus #1) ngoài danh sách trong plan.
8. **Trình duyệt:** `npx playwright@1.66.1 install chromium` (đã tải trong phiên). Thư viện hệ thống (Task 0 Bước 3, cần sudo) hoá ra không thiếu trên máy này; CI dùng `--with-deps`.

## Chưa kiểm
- **CI chưa chạy** (chưa push; plan buộc hỏi Khánh trước mỗi lần push). Thời gian job ≤ 25 phút chưa đo. Rủi ro: build ảnh `web` + `landing` trong `make e2e-up` tăng thời gian CI.

## Bằng chứng
- Đỏ có chủ ý: đổi tên mục menu mong đợi thành `Tổng quanX` → `✘ login → menu → logout ... expect(locator).toBeVisible() failed`; đã hoàn tác.
- Xanh: `make e2e` → `7 passed` bốn lần liên tiếp (29–39 s); test `unavailable` quan sát được trên trình duyệt thật (gồm login và chờ), trong 75 s timeout và ≤ 30 s assertion.
