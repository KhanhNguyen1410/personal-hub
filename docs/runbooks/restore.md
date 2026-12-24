# Runbook: backup và khôi phục

Mỗi backup là một file `hub-<giờ UTC>-<daily|deploy>.tar`: ba dump (`hub`, `temporal`, `temporal_visibility`), file tài liệu và số dòng
từng bảng. Mỗi phần mã hoá riêng bằng age, `manifest.json` chỉ chứa checksum. Cần **khoá age riêng của bạn** để mở.

> Chưa bước nào ở đây chạy trên VPS thật. Đã chạy thật trên máy dev, với Postgres tạm và khoá tạm.

Backup **không** chứa mật khẩu role DB, khoá ký JWT và `HUB_CORE_MFA_KEY`. Chúng ở `deploy/secrets/staging.enc.yaml`. Mất
`HUB_CORE_MFA_KEY` thì khôi phục xong vẫn phải đăng ký lại 2FA (`mfa.md`).

## Hằng ngày

- VPS tự backup lúc 02:15 giờ Việt Nam, giữ 14 bản `daily` và 14 bản `deploy`.
- Bản mới nhất cũ hơn 26 giờ: bot cảnh báo nhắn, 6 giờ một lần tới khi sửa xong.
- `make backup-pull host=<tên máy Tailscale>`: kéo bản còn thiếu về `~/personal-hub-backups`, kiểm checksum. Lệnh cũng đỏ khi
  bản mới nhất quá 26 giờ: VPS chết hẳn thì bot trên đó không nhắn được.

## Hằng tháng: diễn tập

`make restore-drill` (mặc định lấy bản mới nhất, hoặc `backup=<file>`). Lệnh dựng một Postgres tạm không có mạng, khôi phục, so số dòng
từng bảng, kiểm SHA-256 từng tài liệu, in thời gian rồi xoá sạch. Không đụng môi trường nào.

| Đỏ vì | Nghĩa là |
|---|---|
| `does not match its checksum`, `not a readable backup` | file hỏng: kéo lại, hoặc thử bản khác |
| `no identity matched` | không phải khoá age đã nhận backup này |
| `has N rows, the backup counted M` | khôi phục thiếu dữ liệu: không dùng bản này, tìm nguyên nhân |
| `the file is missing` | có dòng tài liệu mà không có file. Nếu bạn xoá tài liệu đúng lúc đang backup thì chạy lại backup; nếu không, file đã mất từ trước |

Tắt ngang lệnh (kill -9, mất điện) thì container tạm chứa dữ liệu rõ còn lại: tìm bằng `docker ps -a --filter name=hub-restore-drill-`, xoá
bằng `docker rm -f -v <tên>`.

## Khôi phục thật

**Xoá dữ liệu hiện có.** Chạy trên máy bạn, vì khoá riêng ở đó; dữ liệu rõ đi thẳng qua SSH vào container, không nằm trên đĩa VPS.

1. Tạm dừng tự deploy (P6 Task 6), nếu không 2 phút sau service bật lại.
2. Còn đọc được dữ liệu hiện tại thì backup nó trước: trên VPS `sudo systemctl start hub-backup`, rồi `make backup-pull`.
3. Máy mới tinh: chạy stack một lần để có container, role và volume.
4. Dừng mọi service, trừ `postgres`. Lệnh từ chối nếu còn service khác chạy.
5. User `ops` cố ý không ở trong nhóm `docker` (ở đó là có quyền root mà không cần mật khẩu). Trên VPS: `sudo gpasswd -a ops docker`; khôi phục xong
   thì `sudo gpasswd -d ops docker`.
6. `make restore env=staging backup=<file> host=ssh://ops@hub-staging`, gõ lại `staging` khi được hỏi. Lệnh tự diễn tập trước;
   diễn tập đỏ thì không đổi gì.
7. Khởi động lại service (migration tự đưa schema lên bản hiện tại), đăng nhập thử, tải thử một tài liệu.
8. `make orphan-files env=staging host=...`: file upload sau thời điểm backup giờ không còn dòng nào trỏ tới.

Lệnh báo lỗi giữa chừng: database đang dở, **đừng** khởi động service; chạy lại đúng lệnh đó.

`env=dev` trỏ vào `personal-hub-dev` trên máy này.

## File mồ côi

`make orphan-files env=<tên> [host=...]` chỉ liệt kê. Thêm `delete=1` mới xoá. File chưa đủ một giờ tuổi bị bỏ qua.

## Cài trên VPS

| Thứ | Ở đâu |
|---|---|
| Script | `/usr/local/lib/hub/hub_backup.py`, Python ≥ 3.12, không cần gói pip |
| Unit | `hub-backup.{service,timer}`, `hub-backup-check.{service,timer}`; bật hai timer |
| Chương trình | `docker`; `age` **1.4.0 từ bản phát hành** (bản của apt không đọc được khoá hậu lượng tử); `rclone` khi dùng S3 |
| `/etc/hub/backup.toml` | cấu hình, xem dưới. Phải có, kể cả khi rỗng |
| `/etc/hub/backup-recipients.txt` | khoá age **công khai** của bạn, mỗi dòng một khoá |
| `/etc/hub/alert_bot_token`, `alert_chat_id` | của bot cảnh báo, 0600 root |
| `/var/lib/hub/backups` | tạo trước, `2750 root:<nhóm của user SSH>` để `backup-pull` đọc được. Nhóm đó là `ops` |

```toml
# Mọi dòng đều tuỳ chọn; đây là mặc định.
project = "personal-hub-staging"        # container <project>-postgres-1, volume <project>_learning_files
target = "/var/lib/hub/backups"         # hoặc "rclone:<remote>:<bucket>/<thư mục>"
recipients_file = "/etc/hub/backup-recipients.txt"
work_dir = "/var/lib/hub/backup-work"
keep = 14
rclone_config = "/etc/hub/rclone.conf"
bot_token_file = "/etc/hub/alert_bot_token"
chat_id_file = "/etc/hub/alert_chat_id"
```

- Đích ngoài `/var/lib/hub`: thêm `ReadWritePaths` cho `hub-backup.service`.
- Đích là S3 thì VPS không giữ bản nào và `make backup-pull` (kéo qua SSH) không dùng được nữa; lấy file bằng `rclone copy`.
- Chạy tay: `hub_backup.py run [--kind deploy]`, `check-age`, `verify <file>`. Exit 0 là xong, 1 là hỏng, 2 là gõ sai lệnh.
- `systemctl start hub-backup` bị từ chối sau ba lần hỏng: `systemctl reset-failed hub-backup`.
