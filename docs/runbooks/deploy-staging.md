# Runbook: deploy staging và quay về

Merge vào `main` → CI đăng bản phát hành → trong khoảng 2 phút VPS tự kéo về và cài (ADR-021). Bình thường không phải làm gì.

> Chưa bước nào ở đây chạy trên VPS thật. Đã chạy thật trên máy dev, với registry tạm và một Compose nhỏ của riêng test.

## Lệnh hằng ngày (chạy trên máy dev)

| Lệnh | Việc |
|---|---|
| `make staging-status` | bản đang chạy, bản trước, bản lỗi, đang tạm dừng không, vì sao chưa cập nhật được |
| `make rollback` | về bản ngay trước, rồi **tạm dừng** tự cập nhật |
| `make rollback to=<sha>` | về một bản bất kỳ **từng chạy** trên VPS (7 đến 40 ký tự) |
| `make staging-pause` | ngừng nhận bản mới |
| `make staging-resume` | nhận lại bản mới. Bản đã lỗi hoặc đã rollback khỏi thì bỏ qua, chờ bản sau |
| `make staging-resume retry=1` | như trên, và cho các bản đã lỗi một cơ hội nữa |

Mặc định SSH tới tên máy Tailscale `hub-staging`; tên khác thì thêm `host=<tên>`. Lệnh báo "another deploy is running" thì đợi rồi thử lại.

## Khi bot cảnh báo nhắn

| Tin | Nghĩa là | Làm gì |
|---|---|---|
| `❌ release X failed ... Y runs again` | X hỏng, đã tự về Y | đọc log, sửa, merge bản mới. X không tự cài lại |
| `❌ ... no earlier release` | lần cài đầu hỏng | đọc log, sửa rồi merge; hoặc `make staging-resume retry=1` nếu lỗi nằm ở VPS (DNS, chứng chỉ) |
| `🔥 ... failed too` | cả bản cũ cũng không lên | cần người. VPS vẫn thử lại mỗi 2 phút, và vẫn nhận bản mới có sửa |
| `🔥 ... did not come up after a restart` | VPS khởi động lại mà bản hiện tại không lên | như trên |
| `⚠️ no update is possible (backup ...)` | backup hỏng nên chưa đổi gì | sửa backup (`restore.md`); tự thử lại sau 30 phút |
| `⚠️ no update is possible (latest / pull ...)` | không tới được registry quá 30 phút | thường là GHCR hoặc mạng; kiểm package còn công khai không |
| `⚠️ ... (decrypt ...)` | không mở được file bí mật | khoá age trên VPS, hoặc file chưa mã hoá cho khoá đó (`rotate-secrets.md`) |

Log đầy đủ, trên VPS: `sudo journalctl -u hub-deploy -n 200`. Log của container: `docker logs personal-hub-staging-core-1`.

## Thứ tự một lần deploy

1. Kéo `:staging`, từ đó chỉ dùng digest. Kiểm chặt manifest, kéo đủ image.
2. Giải mã bí mật vào `/run/hub/<bản>/` (RAM).
3. Backup. Từ đầu tới đây hỏng thì **không có gì thay đổi**, lần sau thử lại.
4. Postgres của bản mới, đặt lại mật khẩu các role, chạy migration.
5. Khởi động service, đăng ký lại service client, chờ container healthy.
6. Hỏi các đường dẫn trong `deploy/staging.json` qua tên miền, rồi kiểm không container nào khởi động lại liên tục.
7. Ghi là bản hiện tại; xoá file, bí mật và image của các bản khác, trừ bản ngay trước.

Hỏng từ bước 4: khởi động lại bản cũ với file và bí mật **của chính bản cũ**. Schema giữ nguyên ở bản mới: không bao giờ migration lùi.
Vì vậy migration xoá cột phải đi sau ít nhất một bản không còn dùng cột đó.

## Tình huống hiếm

- **VPS khởi động lại:** `/run` trống nên `core` chưa lên được; timer chạy sau 30 giây, giải mã lại và khởi động lại. Kể cả khi đang tạm dừng.
- **Mất điện giữa lúc deploy:** lần chạy sau làm tiếp; mất điện hai lần ở cùng một bản thì coi là bản lỗi và quay về.
- **`state.json is damaged`:** đừng xoá ngay. Xem `/var/lib/hub/state.json`; hỏng thật thì đổi tên file đó. Script sẽ cài lại bản mới nhất, có backup
  trước vì volume dữ liệu còn, nhưng quên các bản cũ nên chưa rollback được cho tới lần deploy kế tiếp.
- **`the data volume is gone although a release is installed`:** script không bao giờ tự coi đây là máy mới. Tìm hiểu volume mất ở đâu trước;
  khôi phục theo `restore.md`.
- **Backup hỏng vì chính Postgres hỏng:** deploy bị chặn, đúng ý đồ. Sửa Postgres bằng tay trước.
- **Khôi phục backup:** `make staging-pause` trước, `make staging-resume` sau.

## Bí mật

Không nằm trong log, tham số lệnh hay `/var/lib/hub`. **Giới hạn cần biết:** Docker lưu env của container trong `/var/lib/docker` (chỉ root đọc được),
nên mật khẩu DB vẫn có mặt trên đĩa ở đó. File khoá ký JWT thì không.

## Cài trên VPS

| Thứ | Ở đâu, quyền |
|---|---|
| Script | `/usr/local/lib/hub/hub_deploy.py` cạnh `hub_backup.py`, `root:root` 0644. Python ≥ 3.12, không cần gói pip |
| Unit | `hub-deploy.{service,timer}`; bật timer |
| Chương trình | `docker` và plugin Compose; `sops` 3.13.3 trong `/usr/local/bin`; `age` 1.4.0 (cho backup) |
| `/etc/hub/deploy.toml` | cấu hình, phải có, kể cả khi rỗng |
| `/etc/hub/age.key` | khoá age riêng của VPS, `root:root` 0400 |
| `/etc/hub/backup.toml`, token bot | như `restore.md`. Tên Compose project lấy từ file này |
| `/var/lib/hub` | `root:root` 0755 để nhóm của user SSH vào được `backups` |
| sudo | user SSH chạy được không cần mật khẩu `/usr/bin/python3 /usr/local/lib/hub/hub_deploy.py --config /etc/hub/deploy.toml` với **đúng** các đuôi `status`, `pause`, `resume`, `resume --retry`, `rollback`, `rollback --to [0-9a-f]*`. Đừng để `*` sau tên script: ai đổi được `--config` là chạy được lệnh bằng quyền root |

```toml
# Mọi dòng đều tuỳ chọn; đây là mặc định.
release = "ghcr.io/khanhnguyen1410/personal-hub-release:staging"
origin = "https://staging.ndk-studio.tech"
state_dir = "/var/lib/hub"
run_dir = "/run/hub"              # phải là RAM
age_key_file = "/etc/hub/age.key"
backup_config = "/etc/hub/backup.toml"
key_owner = 10001                 # uid trong container core
health_timeout = 300              # giây; lần đầu còn chờ chứng chỉ HTTPS
settle_seconds = 30
```

- Script **không** nằm trong bản phát hành: sửa `deploy/host/` thì phải chạy lại Ansible.
- Đích backup ngoài `/var/lib/hub`: thêm `ReadWritePaths` cho cả `hub-deploy.service`, không chỉ `hub-backup.service`.
- Image phải để công khai; script không đăng nhập registry.
- Tạo user và 2FA lần đầu: `docker exec -it personal-hub-staging-core-1 python -m core.adapters.cli ...` (`mfa.md`).
