# Checklist bảo mật trước khi mở staging

Làm hết trên máy ảo rồi làm lại trên VPS (P6 Task 8, 9). Chạy lệnh, dán kết quả thật vào cột cuối. "Phải thấy" khác thực tế thì **dừng**, không mở DNS.

Trạng thái 25/12/2026: đã làm trên máy ảo. 26/12/2026: đã làm trên VPS; mục nào cột cuối còn ghi "máy ảo" là chưa làm lại ở VPS.

## Mạng và SSH

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| Cổng mở ra internet | từ máy **ngoài** tailnet: `uv run python -m hub_tools.port_scan staging.ndk-studio.tech --ports 1-65535 --expect 80,443` | chỉ 80, 443 | **VPS 26/12: đúng** |
| Sau khi khởi động lại máy | `sudo reboot`, đợi, quét lại | như trên | máy ảo 25/12: đúng; VPS tự khởi động lại 26/12 để cài bản vá: 80, 443 mở; 22, 2222, 5432, 7233, 8080, 8233 đóng (chưa quét lại đủ 65535 cổng) |
| IPv6 | quét địa chỉ IPv6 của VPS, nếu có | không cổng nào | chưa quét từ ngoài (laptop không có IPv6). Luật là bảng `inet`, `policy drop` cho cả IPv4 và IPv6 |
| Root không SSH được | `ssh root@hub-staging true` | `Permission denied (publickey)` | **VPS 26/12: đúng** |
| Mật khẩu không SSH được | `ssh -o PubkeyAuthentication=no ops@hub-staging true` | `Permission denied (publickey)` | **VPS 26/12: đúng** |
| SSH qua IP công khai | `ssh -o ConnectTimeout=5 ops@<IP công khai> true` | hết giờ | **VPS 26/12: đúng** |
| Container không vào được Tailscale | trên VPS: `sudo docker run --rm busybox:1.37.0 nc -w 5 <IP Tailscale của máy bạn> <cổng đang mở>` | hết giờ; cùng lệnh `nc` chạy thẳng trên VPS thì nối được | **VPS 26/12: đúng** |
| Key expiry của Tailscale | trang quản trị Tailscale, máy `hub-staging` | đã tắt | VPS 26/12: đã tắt |

## Quyền trên máy chủ (SSH vào `hub-staging`)

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| `ops` không vào được Docker | `docker ps` | `permission denied` | **VPS 26/12: đúng** |
| Sudo không mật khẩu chỉ cho lệnh deploy | `sudo -k; sudo -n id` | `a password is required` | **VPS 26/12: đúng** |
| Khoá age của máy chủ | `sudo stat -c '%a %U' /etc/hub/age.key` | `400 root` | **VPS 26/12: đúng** |
| Khoá ký JWT | `sudo find /run/hub -name '*.pem' -printf '%m %U\n'` | mỗi dòng `400 10001` | **VPS 26/12: đúng** |
| `/run/hub` ở trong RAM | `findmnt -no FSTYPE -T /run/hub` | `tmpfs` | **VPS 26/12: đúng** |

## Bí mật

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| File trong repo mã hoá hết | `uv run pre-commit run encrypted-secrets --all-files` | `Passed` | 26/12: `Passed`, có `staging.enc.yaml` |
| Không có bí mật trong log | trên VPS: `sudo journalctl -u hub-deploy -u hub-backup \| grep -ciE 'PRIVATE KEY\|password='` | `0` | **VPS 26/12: đúng** |
| `core` không giữ biến dev | `sudo docker inspect personal-hub-staging-core-1 --format '{{range .Config.Env}}{{println .}}{{end}}' \| cut -d= -f1 \| grep HUB_DEV` | không có dòng nào | **VPS 26/12: đúng** |
| Bản sao khoá age của Khánh | mở trình quản lý mật khẩu | có. Mất khoá này là mất **mọi** backup | Khánh báo đã cất 25/12 |

Lệnh `docker inspect` ở trên có `cut` để chỉ in **tên** biến. Đừng bỏ phần đó: giá trị là mật khẩu thật.

## Web và đăng nhập

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| HTTPS và header | `curl -sI https://staging.ndk-studio.tech` | 200, `strict-transport-security`, `x-robots-tag: noindex` | **VPS 26/12: đúng**, chứng chỉ Let's Encrypt thật |
| HTTP chuyển sang HTTPS | `curl -sI http://staging.ndk-studio.tech` | 301 hoặc 308 | **VPS 26/12: đúng** |
| Tên miền lạ không có route | `curl -sk -o /dev/null -w '%{http_code}' -H 'Host: la.example' https://staging.ndk-studio.tech` | `404` | **VPS 26/12: đúng** |
| Route nội bộ bị chặn | `curl -s -o /dev/null -w '%{http_code}' -X POST https://staging.ndk-studio.tech/api/core/v1/auth/token` | `404` hoặc `405` của nginx, không phải `401`/`422` của `core` | **VPS 26/12: đúng** |
| Thiếu mã 2FA thì không vào | đăng nhập chỉ bằng mật khẩu | 401 `mfa-required` | VPS 26/12: đúng mật khẩu, sai mã thì bị từ chối (Khánh thử trên trình duyệt) |

## Dữ liệu và phục hồi

| Kiểm | Lệnh | Phải thấy | Kết quả |
|---|---|---|---|
| Backup chạy và còn mới | trên VPS: `systemctl list-timers 'hub-*'` | ba timer, có lần chạy kế tiếp | **VPS 27/12: đúng**, bản hằng ngày đầu tiên tự chạy lúc 19:15 UTC 26/12, 1,6 MB |
| Khôi phục được | `make backup-pull`, rồi `make restore-drill` | drill xanh | **VPS 26/12: đúng**, 596 dòng, 10 giây; chưa có tài liệu nào để so |
| Bảo trì chặn được timer | `make staging-maintenance`, đợi 5 phút, `make staging-status`, `sudo docker ps` | `maintenance: on`, chỉ có `postgres` | **máy ảo 25/12: đúng** |
| Rollback được | `make rollback`, `make staging-status`, `make staging-resume` | bản trước chạy, cập nhật tạm dừng, rồi bật lại | máy ảo 25/12: đúng; **VPS 26/12: đúng** |
| Cảnh báo tới điện thoại | làm một backup hỏng có chủ đích trên **máy ảo** (đổi tên file người nhận) | có tin Telegram | VPS 26/12: Khánh nhận được tin `there is no backup at all` |

## Còn lại

- [ ] `before-going-live.md` đã tick hết.
- [ ] Khánh đã đọc luồng deploy, bí mật, firewall và hỏi xong (điểm dừng bắt buộc số 2, spec §13).
