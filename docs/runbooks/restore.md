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
- Mỗi lần kéo chỉ xoá tối đa 3 bản cũ trên máy bạn, phần còn lại để lần sau. `backups on the server are from the future`: đồng hồ VPS sai, hoặc có
  người đặt file giả. **Kiểm VPS trước**, đừng xoá gì trên máy bạn.
- Backup từ chối database không có bảng nào (`holds no table`): đó là mất dữ liệu, không phải backup. Bản cũ còn nguyên.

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

Tạm dừng (`staging-pause`) là **không đủ**: sau reboot timer vẫn bật lại service, và backup hằng ngày vẫn dump database đang dở. Phải dùng **bảo trì**.

### Máy đang có dữ liệu

| Bước | Ở đâu | Lệnh | Phải thấy |
|---|---|---|---|
| 0. **Chép file định khôi phục ra chỗ khác.** Chỉ giữ 14 bản mỗi loại, nên bước 1 có thể xoá đúng bản cũ nhất | máy bạn | `cp ~/personal-hub-backups/<file> ~/` | dùng bản này ở bước 4 |
| 1. Backup dữ liệu hiện tại, nếu còn đọc được | VPS | `sudo systemctl start hub-backup` | không lỗi |
| | máy bạn | `make backup-pull host=hub-staging` | `up to date` |
| 2. Vào bảo trì: dừng mọi thứ trừ Postgres, chặn deploy và backup | máy bạn | `make staging-maintenance` | dòng `maintenance: on` |
| 3. Cho `ops` dùng Docker (bình thường cố ý không cho: nhóm này ngang quyền root) | VPS | `sudo gpasswd -a ops docker` | |
| 4. Khôi phục. Tự diễn tập trước; diễn tập đỏ thì không đổi gì | máy bạn | `make restore env=staging backup=<file> host=ssh://ops@hub-staging`, gõ lại `staging` khi được hỏi | `staging now holds ...` |
| 5. Migration, bật service, hết bảo trì | máy bạn | `make staging-reinstall` | `maintenance: off` |
| 6. Kiểm | trình duyệt | đăng nhập, tải thử một tài liệu | |
| | máy bạn | `make orphan-files env=staging host=ssh://ops@hub-staging` | file upload sau thời điểm backup giờ không còn dòng nào trỏ tới |
| 7. Thu lại quyền Docker | VPS | `sudo gpasswd -d ops docker` | |

Mọi lệnh chạy lại được. Mất điện hay reboot ở bất kỳ bước nào thì máy **vẫn ở bảo trì**; làm tiếp từ bước đang dở.

| Gặp | Làm gì |
|---|---|
| Bước 2: `another deploy or a restart is running`, `another backup is still running`, `a service still runs` | đợi rồi chạy lại đúng lệnh đó |
| Bước 4: `is not in maintenance` | làm bước 2. Lệnh cũng từ chối khi không hỏi được máy |
| Bước 4: `postgres is not running` | VPS: `sudo docker start personal-hub-staging-postgres-1` |
| Bước 4 lỗi giữa chừng, hoặc bước 5 báo `did not finish` | database đang dở: chạy lại bước 4 (được dùng file backup khác). Postgres giữ dấu `hub_restore_unfinished` tới khi một lần khôi phục xong trọn vẹn |
| Bước 5: `is older than the release` | bỏ `migrate=no` |
| Bước 5: `Can't locate revision` | backup mới hơn bản đang cài (thường là sau một lần rollback): `make staging-reinstall migrate=no` |
| Bước 5: `does not come up` | vẫn bảo trì, service đã dừng lại, không bản nào bị đánh dấu lỗi. Xem `sudo docker logs personal-hub-staging-core-1`, sửa, chạy lại |
| Bước 5 hỏng mãi vì chính bản hiện tại hỏng | **giữ bảo trì**, làm theo mục "Bản hiện tại hỏng" dưới đây |
| Mất điện đúng lúc bước 5 | Docker có thể tự bật lại service; trong 2 phút timer dừng chúng. Chạy lại bước 5 |

**Bản hiện tại hỏng.** Gỡ cờ bằng tay (`sudo rm /var/lib/hub/backup-work/maintenance` trên VPS) chỉ an toàn trong hai trường hợp:

- **Đã có bản sửa:** merge, đợi job `release` trên GitHub xanh, **rồi mới** gỡ cờ. Trong 2 phút timer backup, migration và cài bản đó. Gỡ sớm hơn thì
  timer thấy không có gì mới: mọi service vẫn dừng mà không có tin nhắn nào.
- **Quay về bản trước:** chỉ khi backup được tạo lúc bản đó đã chạy, hoặc sau đó. Gỡ cờ rồi `make rollback` ngay. Rollback không chạy migration, nên backup cũ
  hơn sẽ cho một schema thiếu mà health **vẫn xanh** (nó chỉ hỏi database có trả lời không).

Đừng để bảo trì qua đêm: không có backup nào được tạo, và quá 26 giờ thì bot cảnh báo nhắn.

### Máy mới tinh

1. Dựng máy theo `deploy-staging.md` (mục "VPS mới"), **trỏ DNS về máy mới**, để timer cài bản mới nhất. Bản đó tạo container, role và volume.
2. `make staging-status`:
   - Có `current`: làm từ bước 2 đến 7 ở trên.
   - `nothing installed yet`: lần cài đầu hỏng. VPS: `sudo docker ps` có `personal-hub-staging-postgres-1` thì vẫn làm bước 2 đến 7 được. Khi đó bước 5
     chỉ gỡ bảo trì; trong 2 phút timer **backup dữ liệu vừa khôi phục** rồi cài bản mới nhất, kể cả bản vừa hỏng. Đang `paused` thì
     `make staging-resume` nữa.
   - Không có Postgres: sửa lỗi cài trước, chưa khôi phục được.

`env=dev` trỏ vào `personal-hub-dev` trên máy này, không có bảo trì: tự dừng service trước (lệnh từ chối nếu còn service chạy), xong tự bật lại.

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
  Đang bảo trì thì `run` bỏ qua (exit 0, có ghi log), `run --kind deploy` là lỗi.
- `systemctl start hub-backup` bị từ chối sau ba lần hỏng: `systemctl reset-failed hub-backup`.
