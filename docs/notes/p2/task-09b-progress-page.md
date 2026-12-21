# P2 sau Task 9: trang "Tiến độ" trong Hub

- Menu của Hub đọc từ registry, mà mọi mục registry phải trả lời `GET /manifest` (ADR-006). Trang này không có backend,
  nên container `web` tự phục vụ `/manifest` từ file tĩnh `web/manifest.json` (nginx `location = /manifest`).
  Gateway không route đường này; chỉ `core` gọi qua mạng Compose.
- Thêm trang = một thư mục `web/src/modules/progress/` + một dòng trong `deploy/registry.yaml` và `registry.e2e.yaml`;
  không sửa shell (G1). **Phải restart `core`** vì registry chỉ đọc lúc khởi động.
- Nội dung là link tới artifact trên claude.ai (mở tab mới, `rel="noopener noreferrer"`), không phải iframe: CSP của Hub
  `default-src 'self'` chặn, và artifact đòi đăng nhập claude.ai riêng. Đó là ảnh chụp ngày 21/12/2026, không tự cập nhật.
- Chỉ chạy khi `web` chạy: `make up` không có profile `web` thì mục menu báo `unavailable`.
- Test: `web/tests/ProgressPage.test.tsx`, `web/e2e/progress.spec.ts`, và `test_web_manifest_follows_the_manifest_contract`
  (canh `web/manifest.json` theo contract, vì gõ sai thì menu im lặng mất mục).
