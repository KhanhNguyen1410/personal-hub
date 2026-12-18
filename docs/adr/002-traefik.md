# ADR-002: Traefik làm gateway, file provider, verify JWT ở service

- Trạng thái: chấp nhận (2026-12-18)

## Bối cảnh

Mọi request vào Hub đi qua một cổng duy nhất (`https://localhost:8443`): TLS, route theo prefix, rate limit,
CORS và header bảo mật. Gateway phải nhẹ (spec §8: `mem_limit` 64 MB) và không được là điểm làm hỏng G2
(service vẫn verify token được khi `core` chết).

## Quyết định

- **Traefik v3** thay Kong / APISIX. Kong và APISIX cần thêm database (Postgres hoặc etcd) và nặng hơn nhiều;
  nhu cầu của ta (route, rate limit, CORS, TLS) Traefik có sẵn trong một container, cấu hình bằng YAML.
- **File provider thay Docker provider.** Docker provider cần mount `/var/run/docker.sock`, tức quyền root trên host
  cho một container hướng ra mạng. Đổi lại ta khai báo route bằng tay (`deploy/traefik/dynamic/`), đủ cho 8 service.
- **Verify JWT ở từng service (`hub_common.auth`), không dùng `forwardAuth`.** `forwardAuth` gọi `core` cho mỗi request,
  nên `core` chết là mọi API chết. Verify offline bằng JWKS đã cache giữ được G2.
- **`X-Request-Id` do service tạo** (middleware `hub_common.web`). Traefik không có middleware sẵn cho việc này, chỉ có
  plugin cộng đồng; không thêm một phần phụ thuộc chỉ để sinh UUID. Access log chỉ giữ lại header đó.
- **Không gửi HSTS ở dev.** HSTS trên `localhost` ép HTTPS cho mọi cổng `localhost` của máy, kể cả dự án khác.
  Bật ở P6 cùng domain thật.
- **Không đặt `forwardedHeaders.trustedIPs`.** Traefik ghi đè `X-Forwarded-For` do client gửi bằng IP thật, nên `core`
  (chạy uvicorn với `--forwarded-allow-ips=*`, không publish cổng) tin được header này.

## Hệ quả

- Cert tự ký (`make up` tạo ở `var/certs/`); trình duyệt cảnh báo một lần.
- Thêm service = thêm router + service vào `routes.yaml`; Traefik tự nạp lại (watch).
- Rate limit theo IP phía gateway; backoff đăng nhập theo IP ở `core` là lớp riêng (Task 9).
