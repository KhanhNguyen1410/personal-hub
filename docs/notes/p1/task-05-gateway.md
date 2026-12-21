# Task 5: Gateway Traefik · Những điều cần lưu ý

Code: `deploy/traefik/`, `tools/hub_tools/src/hub_tools/certs.py`, service `gateway` trong `deploy/compose/compose.yaml`
Kiểm tra: `make check`, `make up`, `make smoke`

## Cần lưu ý
1. **`.env` có sẵn không tự nhận biến mới.** `make setup` chỉ tạo `.env` khi chưa có. Máy đã có `.env` phải thêm tay
   5 biến `HUB_GATEWAY_*`, `HUB_CORE_PUBLIC_ORIGIN`, `HUB_CORE_ISSUER` (compose báo `required variable ... is missing`).
2. **`var/` bị git ignore**, gồm private key TLS. Cert tạo ở `make up`, không ghi đè nếu đã có; muốn xoay thì xoá `var/certs/`.
3. **Healthcheck Traefik** dùng `wget` của busybox gọi `/ping` (image không có curl). Đã đổi từ `traefik healthcheck --ping` ngày 2026-12-21 vì lệnh đó mất ~38 s dưới `mem_limit: 64m`. `ping: {}` nằm trên entrypoint `traefik` (:8080).
4. **Router `core-auth` có `priority: 20`** cao hơn `core-api`; nếu không, Traefik xếp theo độ dài rule và dễ nhầm khi thêm rule.
5. **`/api/core/.well-known/*` và `/health/*` không có router**, nên 404 của Traefik (text/plain), khác 404 của `core`
   (problem+json). Test `test_core_is_reachable...` dựa vào khác biệt này.
6. **Test rate limit ngủ 25 s** để bucket đầy lại; nó nằm ở file riêng để thấy rõ tác dụng phụ.
7. **Chưa kiểm được IP giả trong `X-Forwarded-For`** từ ngoài: để Task 9. Ghi `# WATCH:` trong `traefik.yaml`.
8. **Thêm dependency `cryptography`** cho `hub-tools` (tạo cert tự ký).

## Lệch so với plan
- Thêm `priority` cho hai router (xem mục 4).
- `HUB_CORE_PUBLIC_ORIGIN`/`HUB_CORE_ISSUER` chuyển từ dòng comment sang giá trị thật trong `.env.example`; compose vẫn giữ default cũ.
