# Checklist bảo mật trước khi mở staging

Làm hết trên máy ảo rồi làm lại trên VPS (P6 Task 8, 9). Chạy lệnh, dán kết quả thật vào cột cuối. "Phải thấy" khác thực tế thì **dừng**, không mở DNS.

Trạng thái 24/12/2026: **chưa chạy mục nào trên máy ảo hay VPS.** Cột cuối ghi bằng chứng đang có, thấp hơn mức cần.

## Mạng và SSH

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| Cổng mở ra internet | từ máy **ngoài** tailnet: `uv run python -m hub_tools.port_scan staging.ndk-studio.tech --ports 1-65535 --expect 80,443` | chỉ 80, 443 | container: đúng, quét đủ 65535 cổng |
| Sau khi khởi động lại máy | `sudo reboot`, đợi, quét lại | như trên | chưa chạy (container chỉ dựng lại, không có boot thật) |
| IPv6 | quét địa chỉ IPv6 của VPS, nếu có | không cổng nào | chưa chạy |
| Root không SSH được | `ssh root@hub-staging true` | `Permission denied (publickey)` | container: đúng |
| Mật khẩu không SSH được | `ssh -o PubkeyAuthentication=no ops@hub-staging true` | `Permission denied (publickey)` | container: đúng |
| SSH qua IP công khai | `ssh -o ConnectTimeout=5 ops@<IP công khai> true` | hết giờ | container: đúng, bằng mạng giả |
| Container không vào được Tailscale | trên VPS: `sudo docker run --rm busybox:1.37.0 nc -w 5 <IP Tailscale của máy bạn> <cổng đang mở>` | hết giờ; cùng lệnh `nc` chạy thẳng trên VPS thì nối được | luật thật, 5 container đóng vai mạng: chặn cả `docker0` lẫn `br-*`; ra internet và trả lời vẫn qua |
| Key expiry của Tailscale | trang quản trị Tailscale, máy `hub-staging` | đã tắt | chưa làm |

## Quyền trên máy chủ (SSH vào `hub-staging`)

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| `ops` không vào được Docker | `docker ps` | `permission denied` | container: đúng |
| Sudo không mật khẩu chỉ cho lệnh deploy | `sudo -k; sudo -n id` | `a password is required` | container: đúng |
| Khoá age của máy chủ | `sudo stat -c '%a %U' /etc/hub/age.key` | `400 root` | container: đúng |
| Khoá ký JWT | `sudo find /run/hub -name '*.pem' -printf '%m %U\n'` | mỗi dòng `400 10001` | test với Docker thật: đúng |
| `/run/hub` ở trong RAM | `findmnt -no FSTYPE -T /run/hub` | `tmpfs` | chưa chạy |

## Bí mật

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| File trong repo mã hoá hết | `uv run pre-commit run encrypted-secrets --all-files` | `Passed` | hook có rồi; chưa có `staging.enc.yaml` |
| Không có bí mật trong log | trên VPS: `sudo journalctl -u hub-deploy -u hub-backup \| grep -ciE 'PRIVATE KEY\|password='` | `0` | test với Docker thật: output không chứa bí mật |
| `core` không giữ biến dev | `sudo docker inspect personal-hub-staging-core-1 --format '{{range .Config.Env}}{{println .}}{{end}}' \| cut -d= -f1 \| grep HUB_DEV` | không có dòng nào | test cấu hình đã ghép: đúng |
| Bản sao khoá age của Khánh | mở trình quản lý mật khẩu | có. Mất khoá này là mất **mọi** backup | chưa làm |

Lệnh `docker inspect` ở trên có `cut` để chỉ in **tên** biến. Đừng bỏ phần đó: giá trị là mật khẩu thật.

## Web và đăng nhập

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| HTTPS và header | `curl -sI https://staging.ndk-studio.tech` | 200, `strict-transport-security`, `x-robots-tag: noindex` | test với Traefik thật: đúng header; chứng chỉ mới thử với máy chủ ACME giả |
| HTTP chuyển sang HTTPS | `curl -sI http://staging.ndk-studio.tech` | 301 hoặc 308 | test với Traefik thật: đúng |
| Tên miền lạ không có route | `curl -sk -o /dev/null -w '%{http_code}' -H 'Host: la.example' https://staging.ndk-studio.tech` | `404` | test với Traefik thật: đúng |
| Route nội bộ bị chặn | `curl -s -o /dev/null -w '%{http_code}' -X POST https://staging.ndk-studio.tech/api/core/v1/auth/token` | `404` hoặc `405` của nginx, không phải `401`/`422` của `core` | test với Traefik thật, 26 biến thể đường dẫn: đúng, sau khi chặn `%2F` |
| Thiếu mã 2FA thì không vào | đăng nhập chỉ bằng mật khẩu | 401 `mfa-required` | test integration của `core`: đúng |

## Dữ liệu và phục hồi

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| Backup chạy và còn mới | trên VPS: `systemctl list-timers 'hub-*'` | ba timer, có lần chạy kế tiếp | container: bật được; chưa backup thật |
| Khôi phục được | `make backup-pull`, rồi `make restore-drill` | drill xanh | test với Postgres thật, dữ liệu giả: đúng |
| Bảo trì chặn được timer | `make staging-maintenance`, đợi 5 phút, `make staging-status`, `sudo docker ps` | `maintenance: on`, chỉ có `postgres` | test với stack nhỏ: đúng, kể cả khi `/run` trống như sau reboot |
| Rollback được | `make rollback`, `make staging-status`, `make staging-resume` | bản trước chạy, cập nhật tạm dừng, rồi bật lại | test với stack nhỏ: đúng |
| Cảnh báo tới điện thoại | làm một backup hỏng có chủ đích trên **máy ảo** (đổi tên file người nhận) | có tin Telegram | chưa chạy |

## Còn lại

- [ ] `before-going-live.md` đã tick hết.
- [ ] Khánh đã đọc luồng deploy, bí mật, firewall và hỏi xong (điểm dừng bắt buộc số 2, spec §13).
