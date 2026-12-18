# Task 12: Hub SPA 2 (menu động, module) · Những điều cần lưu ý

Code: `web/src/hub/{modules.ts,registry/,shell/ModuleMissing.tsx}`, `web/src/modules/core/`, `web/src/router.tsx`
Kiểm tra: `make web-check`, `make check`, `make e2e-up`

## Cần lưu ý
1. **Thêm service FE = thêm thư mục `web/src/modules/<svc>/index.ts`** (default export `HubModule`); `import.meta.glob` tự gom, shell không sửa. Service có trong registry mà chưa có thư mục → route `$` (splat) hiện `module-missing`.
2. **Mỗi service một mục menu** (tiêu đề của registry, link tới `menu[0].path`, hoặc `/hub/<name>` nếu `unavailable` vì lúc đó `menu` rỗng). Menu con nhiều mục chưa được dựng (chưa service nào cần).
3. **`unavailable` vẫn là `<a href>`** (để vai trò `link` đúng như plan) nhưng `aria-disabled`, `tabIndex=-1`, `preventDefault` khi bấm, và CSS `pointer-events: none`.
4. **`Link to` ép kiểu** vì đường dẫn đến từ registry lúc chạy; basepath `/hub` bị cắt khỏi path trong manifest (router tự thêm lại).
5. **Registry lỗi mà chưa có dữ liệu** → `role="alert"` "Không tải được menu."; có dữ liệu cũ thì giữ menu cũ (TanStack Query giữ `data`).
6. **Polling 10 s, tắt khi tab ẩn** (`refetchIntervalInBackground: false`).
7. **CSS ở `web/src/styles.css`** (file riêng, hợp CSP `style-src 'self'`), tối thiểu; Task 13 lo phần thẩm mỹ của landing, không phải Hub.
8. `tsconfig` thêm `vite/client` (cho `import.meta.glob` và import CSS).

## Phép đo (tiêu chí xong)
`make e2e-up`, `docker compose stop demo`, đo bằng API qua gateway: `unavailable` sau **16.7 s**. Cộng chu kỳ poll tối đa 10 s của SPA ⇒ tối đa ≈ **26.7 s** ≤ 30 s. Chưa đo bằng đồng hồ trên trình duyệt thật; test e2e Task 14 (`≤ 30 s`) sẽ đo.
