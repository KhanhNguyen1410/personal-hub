# Task 11: Hub SPA 1 (công cụ FE, đăng nhập, phiên) · Những điều cần lưu ý

Code: `web/src/hub/auth/{session,api,problem}.ts`, `web/src/hub/shell/`, `web/src/router.tsx` · Gateway: `deploy/traefik/dynamic/`
Kiểm tra: `make web-check`, `make check`, `make up profile=web`

## Cần lưu ý
1. **Token chỉ nằm trong biến module.** Reload mất token; `beforeLoad` của layout gọi `restoreSession()` (refresh bằng cookie HttpOnly) trước khi dựng trang.
2. **Refresh có 3 lớp chống tự huỷ phiên** (Review Focus #1): single-flight trong tab (`inflight`), `navigator.locks` giữa các tab, và `tokenGeneration` — nếu trong lúc chờ lock tab khác đã broadcast token mới thì bỏ gọi API (gọi lại với cookie cũ sẽ bị server coi là "dùng lại").
3. **`apiFetch` so sánh token đã dùng**: request 401 thứ hai thấy token đã đổi thì chỉ thử lại, không refresh lần nữa. Nếu không, hai request 401 đến cách nhau vài ms sẽ tạo hai lần refresh.
4. **BroadcastChannel gửi access token cho các tab cùng origin** (token nằm trong bộ nhớ của chúng rồi, không rò ra ngoài origin).
5. **Test cần bọc `fetch`** (setup.ts): fetch của Node không nhận URL tương đối. msw 3 dùng `onUnhandledFrame`, không phải `onUnhandledRequest`.
6. **`router.state.location.pathname` không có basepath** (`/login`, không phải `/hub/login`).
7. **CSP của `/hub`**: `default-src 'self'; connect-src 'self'; ... style-src 'self' 'unsafe-inline'`. Không inline script. Task 12 dùng CSS file/inline style, không thêm nguồn ngoài.
8. **`npm install` là lệnh `ask`**; đã cài: react, react-dom, @tanstack/react-query, @tanstack/react-router, vite, @vitejs/plugin-react, vitest, @vitest/coverage-v8, @testing-library/{react,user-event,jest-dom}, jsdom, msw, @types/react{,-dom}, @biomejs/biome, typescript@6.0.3.
9. **CI**: thêm setup-node + `npm ci`, và `make seed-dev-user` sau `make up` (smoke test đăng nhập cần user dev; Task 7 quên bước này).
10. **Dockerfile `web`** build từ gốc repo (`npm ci --workspace web`). Khi thêm `landing` (Task 13) phải `COPY landing/package.json` để lock khớp.

## Lệch so với plan
- **Chưa sửa `.claude/settings.json`** (allow `make web-check`, `make e2e`, `npm run`; ask `npm install`): auto mode chặn việc tự đổi quyền của chính mình. Khánh cần tự thêm 4 dòng đó.
- **Test viết sau code** cho phần `session.ts`/`api.ts` (không quan sát pha đỏ): lệch quy trình TDD, bù bằng test phủ 97% dòng và cả 6 case plan yêu cầu.
- **Chưa kiểm tay trên trình duyệt thật** (không có trình duyệt trong phiên này); Task 14 (Playwright) kiểm login → reload → logout.
- Router có thêm `/hub/core` hiển thị tên user (placeholder cho Task 12).
