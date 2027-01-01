# Runbook: deploy staging và quay về

Merge vào `main` → CI đăng bản phát hành → trong khoảng 2 phút VPS tự kéo về và cài (ADR-021). Bình thường không phải làm gì.

> Chưa bước nào ở đây chạy trên VPS thật. Đã chạy thật trên máy dev, với registry tạm và một Compose nhỏ của riêng test.

## Lệnh hằng ngày (chạy trên máy dev)

| Lệnh | Việc |
|---|---|
| `make staging-status` | đang bảo trì không, bản đang chạy, bản trước, bản lỗi, đang tạm dừng không, vì sao chưa cập nhật được |
| `make rollback` | về bản ngay trước, rồi **tạm dừng** tự cập nhật |
| `make rollback to=<sha>` | về một bản bất kỳ **từng chạy** trên VPS (7 đến 40 ký tự) |
| `make staging-pause` | ngừng nhận bản mới |
| `make staging-resume` | nhận lại bản mới. Bản đã lỗi hoặc đã rollback khỏi thì bỏ qua, chờ bản sau |
| `make staging-resume retry=1` | như trên, và cho các bản đã lỗi một cơ hội nữa |
| `make staging-maintenance` | trước khi khôi phục: dừng mọi thứ trừ Postgres, không deploy, không backup, kể cả sau reboot |
| `make staging-reinstall` | sau khi khôi phục: migration, bật bản hiện tại, hết bảo trì. `migrate=no` khi backup mới hơn bản đang cài |

Mặc định SSH tới tên máy Tailscale `hub-staging`; tên khác thì thêm `host=<tên>`. Lệnh báo "another deploy or a restart is running" thì đợi rồi thử lại.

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

Tin của `hub-watch` (timer 2 phút, nhắn khi hỏng ba lần kiểm liên tiếp, tức khoảng 4–6 phút; mỗi sự cố nhắn một lần, hết thì nhắn `✅`):

| Tin | Nghĩa là | Làm gì |
|---|---|---|
| `🔥 learning-worker` / `trading-worker ... Mở Hub, mục Duyệt.` | worker chết, `ops` đang xin restart | duyệt trên Hub. Không thấy yêu cầu: xem có tin về `ops-worker` hay `temporal` không |
| `🔥 <service>: the container is exited / restarting / unhealthy` | container không chạy, chạy rồi chết liên tục, hoặc không khoẻ | `docker logs personal-hub-staging-<service>-1`; `docker start ...` nếu nó đã dừng |
| `🔥 <service>: there is no container` | `core`, `gateway`, `postgres` hoặc `temporal` bị xoá mất | `make staging-status`, log của `hub-deploy` |
| `🔥 ops-worker: no check for more than 10 minutes` | container còn chạy nhưng không kiểm gì: treo, Temporal chết, hoặc mất Schedule | xem Temporal trước, rồi `docker restart` `ops-worker` |
| `🔥 postgres: does not answer` | container còn nhưng không trả lời | log của Postgres, đĩa đầy (`df -h`) |
| `🔥 docker: does not answer` | Docker chết; không ai biết container ra sao | `systemctl status docker` |

Log: `sudo journalctl -u hub-watch`. Đang deploy, restart hay bảo trì thì nó bỏ lượt, không nhắn.

Log đầy đủ, trên VPS: `sudo journalctl -u hub-deploy -n 200`. Log của container: `docker logs personal-hub-staging-core-1`.

## Thứ tự một lần deploy

1. Kéo `:staging`, từ đó chỉ dùng digest. Kiểm chặt manifest, kéo đủ image.
2. Giải mã bí mật vào `/run/hub/<bản>/` (RAM).
3. Backup. Chỉ bỏ qua khi chưa có volume, hoặc chưa bản nào cài xong **và** Postgres trả lời là chưa có user. Từ đầu tới đây hỏng thì **không có gì thay đổi**, lần sau thử lại.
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
- **Khôi phục backup:** theo `restore.md`, dùng `staging-maintenance`, không dùng `staging-pause`.
- **Chưa bản nào cài xong mà deploy báo `backup ...`:** volume đã có nên script hỏi Postgres xem đã có user chưa (đang tắt thì bật lại đúng container cũ);
  không hỏi được thì dừng, không migration. Chọn một:
  - Sửa cho container lên: `sudo docker logs personal-hub-staging-postgres-1`, rồi `sudo docker start` nó. Lần thử sau cách 30 phút, hoặc
    `make staging-resume retry=1` để thử ngay.
  - **Chắc chắn** chưa ai tạo user và chưa khôi phục gì vào đó: bỏ dữ liệu, làm lại như máy mới.
    `sudo docker rm -f personal-hub-staging-postgres-1`, `sudo docker volume rm personal-hub-staging_postgres_data`, `make staging-resume retry=1`.

## Bí mật

Không nằm trong log, tham số lệnh hay `/var/lib/hub`. **Giới hạn cần biết:** Docker lưu env của container trong `/var/lib/docker` (chỉ root đọc được),
nên mật khẩu DB vẫn có mặt trên đĩa ở đó. File khoá ký JWT thì không.

## VPS mới: chạy playbook lần đầu

> Playbook đã chạy thật trong container Ubuntu 24.04. **Tailscale, VPS và khởi động lại máy thì chưa.**

Chuẩn bị:

1. VPS cài **Ubuntu 24.04 LTS bản trơn**, dán public key SSH của bạn lúc tạo. Cất mật khẩu root vào trình quản lý mật khẩu: nó chỉ còn dùng
   được ở console web của Hostinger, và đó là đường vào cuối cùng khi Tailscale hỏng.
2. Máy chạy lệnh (WSL) phải ở trong tailnet: cài Tailscale trong WSL rồi `sudo tailscale up`.
3. Trong trang quản trị Tailscale, mục Keys: tạo auth key **dùng một lần, không ephemeral**.
4. Key SSH có passphrase thì `ssh-add` trước: playbook tự SSH thử mà không hỏi gì.
5. Thêm vào `~/.ssh/config`, để `make staging-status` và `make backup-pull` dùng đúng user:

```
Host hub-staging
    User ops
```

Chạy:

| Bước | Lệnh | Bị hỏi gì |
|---|---|---|
| 1 | `make server-bootstrap ip=<IP của VPS>` | fingerprint (so với console web), file public key, mật khẩu `sudo` mới cho user `ops` |
| 2 | `make server-apply ip=<IP của VPS>` | mật khẩu `ops`, auth key Tailscale, token và chat id của **bot cảnh báo** |
| 3 | dán khoá công khai `age1pq…` mà bước 2 in ra vào `staging-vps` trong `.sops.yaml`, `make staging-secrets`, commit, merge | |
| 4 | khi CI đã đăng bản phát hành: `make server-apply` (không còn `ip=`) | mật khẩu `ops` |

- **Giữa bước 3 và 4, thử chứng chỉ** bằng máy chủ thử của Let's Encrypt, để DNS hay firewall sai không ăn vào giới hạn của máy chủ thật. Trên VPS:

```bash
sudo docker create --name hub-rel ghcr.io/khanhnguyen1410/personal-hub-release:staging none
sudo docker cp hub-rel:/deploy /root/hub-cert-test && sudo docker rm hub-rel
sudo docker run -d --name hub-cert-test -p 0.0.0.0:80:80 -p 0.0.0.0:443:443 --tmpfs /acme \
  --env-file /root/hub-cert-test/compose/staging.env -e HUB_GATEWAY_CERT_RESOLVER=letsencrypt-test \
  -v /root/hub-cert-test/traefik:/etc/traefik/config:ro traefik:v3.8.3 --configFile=/etc/traefik/config/traefik.staging.yaml
sleep 30; curl -skv https://staging.ndk-studio.tech 2>&1 | grep issuer    # phải có "(STAGING) Let's Encrypt"
sudo docker logs hub-cert-test 2>&1 | grep ERR                            # không được thì lý do ở đây
sudo docker rm -f hub-cert-test                                           # trả lại cổng 80, 443 trước bước 4
```

- Bước 2 đóng SSH công khai ở **việc cuối cùng**, chỉ khi đã SSH thử được qua Tailscale vào đúng máy đó. Không được thì playbook đỏ, SSH công khai
  vẫn mở: sửa Tailscale rồi chạy lại. Đóng xong nó thử lần nữa; hỏng thì trên VPS có hẹn giờ tự mở lại sau 3 phút.
- Bước 4 bật ba timer, vì tới lúc đó `.sops.yaml` mới có đủ hai khoá. Chưa bật thì chưa có deploy hay backup nào chạy.
- Trong trang quản trị Tailscale, **tắt key expiry** cho `hub-staging` (hoặc dùng auth key có tag). Không tắt thì khoảng 180 ngày sau mất SSH.
- Kiểm từ ngoài: `uv run python -m hub_tools.port_scan staging.ndk-studio.tech --expect 80,443`. Trước lần deploy đầu thì chưa cổng nào mở.
- Đổi gì trong `deploy/ansible/` hay `deploy/host/`: merge rồi `make server-apply`. Xem trước trên máy ảo: `vm.md`.
- Docker và Tailscale không tự cập nhật (chỉ bản vá của Ubuntu tự cài, máy tự khởi động lại lúc 03:30 giờ Việt Nam khi cần). Mỗi tháng:
  `sudo apt update && sudo apt upgrade` trên VPS.

**Mất SSH:** vào console web của Hostinger bằng `root`, mở lại SSH công khai rồi sửa Tailscale:

```bash
mv /etc/hub-firewall.d/public-ssh.off /etc/hub-firewall.d/public-ssh.nft
systemctl reload hub-firewall
```

Chỉ `ops` với SSH key vào được, root thì không. Sửa xong, `make server-apply` đóng lại.

**Đừng** `systemctl restart hub-firewall`: Docker phụ thuộc vào unit đó nên khởi động lại theo. Đổi luật thì `reload`.

## Ansible cài gì

| Thứ | Ở đâu, quyền |
|---|---|
| Script | `/usr/local/lib/hub/hub_deploy.py` cạnh `hub_backup.py`, `root:root` 0644. Python ≥ 3.12, không cần gói pip |
| Unit | `hub-deploy.{service,timer}`; bật timer |
| Chương trình | `docker` và plugin Compose; `sops` 3.13.3 trong `/usr/local/bin`; `age` 1.4.0 (cho backup) |
| `/etc/hub/deploy.toml` | cấu hình, phải có, kể cả khi rỗng |
| `/etc/hub/age.key` | khoá age riêng của VPS, `root:root` 0400. Có hai khoá trong lúc đổi khoá (`rotate-secrets.md`) |
| `/etc/hub/backup.toml`, token bot | như `restore.md`. Tên Compose project lấy từ file này |
| `/var/lib/hub` | `root:root` 0755 để nhóm của user SSH vào được `backups` |
| sudo | user SSH chạy được không cần mật khẩu `/usr/bin/python3 /usr/local/lib/hub/hub_deploy.py --config /etc/hub/deploy.toml` với **đúng** các đuôi `status`, `pause`, `resume`, `resume --retry`, `maintenance`, `reinstall`, `reinstall --no-migrate`, `rollback`, `rollback --to <7 đến 40 ký tự hex>`. Đừng để `*` ở đâu cả: ai đổi được `--config` là chạy được lệnh bằng quyền root |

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
- Tạo user và 2FA lần đầu, trên VPS. Mật khẩu gõ từ bàn phím, không nằm trong lệnh:

```bash
sudo docker exec -it personal-hub-staging-core-1 python -m core.adapters.cli create-user --username <tên> \
  --scope hub:read --scope learning:read --scope learning:write --scope approval:read --scope approval:decide \
  --scope trading:read --scope trading:execute --scope trading:kill
sudo docker exec -it personal-hub-staging-core-1 python -m core.adapters.cli enroll-mfa --username <tên>    # mfa.md
```
