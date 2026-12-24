# Task 3: cấu hình staging

`make staging-config` in cấu hình Compose đã ghép, bí mật thay bằng chữ giữ chỗ.

## File
| File | Việc |
|---|---|
| `deploy/compose/staging.yaml` | chồng lên `compose.yaml`: image theo digest, restart, log, bỏ biến dev, chỉ mở 80 và 443 |
| `deploy/compose/staging.env` | giá trị không bí mật: tên miền, profile, resolver chứng chỉ |
| `deploy/traefik/traefik.staging.yaml` | không có dashboard và API; hai resolver Let's Encrypt (thật và thử) |
| `deploy/traefik/dynamic-staging/` | bản sao của `dynamic/` cộng `Host(...)`, HSTS, `noindex`; test so hai bản |
| `landing/nginx.conf.template` | nginx thay `https://localhost:8443` bằng `HUB_PUBLIC_ORIGIN` lúc trả trang |

## Lỗ hổng đã sửa (có cả ở dev)
`/api/core/v1/auth%2Ftoken` tới được route nội bộ `/v1/auth/token`: Traefik so đường dẫn còn mã hoá, uvicorn thì giải mã rồi mới tìm route.
Giờ entrypoint `websecure` từ chối ký tự mã hoá loại này (`encodedCharacters`, trả 400) ở cả ba file tĩnh. Ai dùng cách này vẫn phải có
secret của service client mới lấy được token, nên đây là mất một lớp chặn, chưa phải mở cửa.

## Lưu ý
- **File trong `dynamic*/` là Go template.** Hai dấu ngoặc nhọn trong *comment* cũng bị chạy, và một lỗi là mất **toàn bộ** route (mọi thứ 404).
- Đổi route hay middleware thì đổi ở cả `dynamic/` và `dynamic-staging/`, test nhắc.
- `ports` phải ghi `0.0.0.0:`. Bỏ trống là mở cả IPv6.
- Digest của Postgres và Traefik là bản build lại mới nhất của cùng tag, lấy từ registry ngày 24/12/2026. Nâng version thì sửa cả `compose.yaml`.
- Chứng chỉ nằm ở volume `gateway_acme`, không có trong backup. Mất thì Traefik xin lại; giới hạn 5 lần mỗi tuần cho cùng tên miền.
- HSTS đang là 1 ngày. Chạy ổn vài tuần thì tăng lên 30 ngày rồi 1 năm (`dynamic-staging/middlewares.yaml`).
- Deploy kiểm tên miền bằng chứng chỉ thật, nên để `letsencrypt-test` trong `staging.env` thì mọi deploy đều hỏng. Thử bằng lệnh riêng trong runbook.

## Quyền của file khoá ký JWT
- `HUB_CORE_STRICT_KEY_PERMISSIONS=true`: `core` không khởi động nếu có file `*.pem` nào mà group hoặc other đọc, ghi hay chạy được. Mặc định `false`.
- Lỗi ghi tên file, mode hiện tại và việc phải làm (`chmod 0400`, đổi chủ file). Không ghi nội dung khoá.

### Lưu ý
- `staging.yaml` đặt biến này thành `true` (có test). Thiếu nó thì `core` vẫn chạy với khoá mở: mặc định lỏng là để khoá dev 0644 còn dùng được.
- Container chạy uid 10001. File 0400 phải thuộc đúng uid đó, nếu không `core` báo `cannot read signing key`.
- Kiểm **mọi** file trong thư mục, không chỉ khoá đang ký: khoá cũ vẫn ký được token hợp lệ cho tới khi bị xoá.
- `make rotate-keys` và `ensure-keys` vẫn tạo file 0644, chỉ dùng cho dev. Staging lấy khoá từ file bí mật (Task 4), không gọi hai lệnh này.
- Chỉ kiểm lúc khởi động. Ai đổi mode sau đó thì lần khởi động sau mới thấy.
