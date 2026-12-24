# Runbook: tạo và xoay bí mật của staging

File: `deploy/secrets/staging.enc.yaml` (ADR-007). Tên đọc được, giá trị mã hoá. Mọi lệnh chỉ in tên.

> Các bước "trên VPS" giả định deploy tự động của P6 Task 6 đã có. Chưa có bước nào ở đây được chạy trên VPS thật.

## Lần đầu

1. `make age-key`: tạo khoá riêng ở `~/.config/sops/age/keys.txt`, in khoá công khai. **Chép file đó vào trình quản lý mật khẩu ngay.**
2. Khoá của VPS do Ansible tạo ngay trên VPS (`/etc/hub/age.key`); `make server-apply` in khoá công khai mỗi lần chạy. Khoá riêng không rời VPS.
3. Điền hai khoá công khai (`age1…`, dài khoảng 2000 ký tự) vào giữa hai dấu nháy ở `khanh` và `staging-vps` trong `.sops.yaml`.
4. `make staging-secrets`, rồi commit `.sops.yaml` và `deploy/secrets/staging.enc.yaml`.

Thiếu khoá nào thì lệnh dừng và nói tên khoá đó. Thêm service cần bí mật mới: thêm tên vào `GENERATED`
(`hub_tools/staging_secrets.py`) rồi chạy lại; giá trị cũ giữ nguyên.

## Xoay

Đổi giá trị trong file (cần khoá age riêng của bạn), commit, để staging deploy, rồi làm bước cuối của loại đó:

| Bí mật | Lệnh | Sau khi deploy |
|---|---|---|
| Mật khẩu DB của service, Temporal | `make staging-secrets rotate="HUB_DB_PASSWORD_CORE"` | không cần gì: mỗi lần deploy đều chạy lại `provision-db.sh` rồi khởi động service với mật khẩu mới (`deploy-staging.md`) |
| Mật khẩu superuser của DB | `make staging-secrets rotate=HUB_POSTGRES_SUPERUSER_PASSWORD` | xem mục dưới |
| Secret của service client | `make staging-secrets rotate=HUB_SERVICE_SECRET_LEARNING_WORKER` | không cần gì: mỗi lần deploy đều đăng ký lại client (DB chỉ giữ hash) |
| Khoá ký JWT | `make staging-secrets rotate=core_signing_keys` | không cần gì. Khoá mới ký, khoá trước đó vẫn được nhận. Chờ ≥ 20 phút mới xoay tiếp (`rotate-jwt-keys.md`) |
| Khoá 2FA | `make staging-secrets rotate=HUB_CORE_MFA_KEY` | **mọi thiết bị 2FA hỏng**, đăng nhập báo 503. Chạy `reset-mfa` rồi `enroll-mfa` cho từng user (`mfa.md`). Chỉ xoay khi nghi lộ |
| Bí mật bên thứ ba (token bot cảnh báo) | `make staging-secrets enter=<TÊN_BIẾN>`, dán giá trị khi được hỏi | thu hồi token cũ ở bên thứ ba. Bot cảnh báo trên VPS đọc file riêng: xoá `/etc/hub/alert_bot_token` rồi `make server-apply` để nhập lại |

Xoay nhiều cái một lần: `rotate="TÊN_1 TÊN_2"`.

### Mật khẩu superuser

`POSTGRES_PASSWORD` chỉ có tác dụng khi volume còn trống. Khi container đã nhận giá trị mới, chạy trong `psql -U postgres` của container:

```sql
\getenv password POSTGRES_PASSWORD
SET log_min_error_statement = panic;  -- câu lệnh lỗi không được ghi mật khẩu vào log
ALTER ROLE postgres PASSWORD :'password';
```

## Đổi khoá age của bạn

1. Sửa `khanh` trong `.sops.yaml`.
2. `make staging-recipients` (cần khoá age riêng đang còn mở được file), rồi commit.
3. `make server-apply`, để backup mới mã hoá cho khoá mới. Giữ khoá cũ chừng nào còn backup cũ.

## Đổi khoá age của VPS

`/etc/hub/age.key` chứa được nhiều khoá. **Không xoá khoá cũ trước:** bản đang chạy và bản trước còn mã hoá cho nó, mất khoá là không rollback và
không khởi động lại được. Thêm khoá mới, đợi hai bản, rồi mới bỏ khoá cũ.

1. Trên VPS, thêm khoá mới vào **cuối** file. Lệnh chỉ in khoá công khai; đứt giữa chừng thì file cũ còn nguyên:

   <!-- add-key -->
   ```bash
   sudo sh -c 'set -eu; umask 077
   part=$(mktemp /etc/hub/age.key.XXXXXX); trap "rm -f $part" EXIT
   cat /etc/hub/age.key > "$part"
   age-keygen >> "$part"
   chmod 0400 "$part"; sync "$part"
   mv "$part" /etc/hub/age.key'
   ```

2. Trên máy bạn: đặt khoá công khai vừa in vào `staging-vps` trong `.sops.yaml`, `make staging-recipients`, commit, merge.
3. Đợi **hai** bản phát hành lên staging: `make staging-status` phải cho `current` và `previous` đều từ commit ở bước 2 trở đi.
4. Trên VPS, bỏ mọi khoá trừ khoá cuối. Lệnh tự thử khoá đó với mọi bản còn trên máy; bản nào không mở được thì nó dừng và **không đổi gì**:

   <!-- drop-key -->
   ```bash
   sudo sh -c 'set -eu; umask 077
   part=$(mktemp /etc/hub/age.key.XXXXXX); trap "rm -f $part" EXIT
   grep "^AGE-SECRET-KEY-" /etc/hub/age.key | tail -n 1 > "$part"
   for file in /var/lib/hub/releases/*/deploy/secrets/staging.enc.yaml; do
     SOPS_AGE_KEY_FILE="$part" sops decrypt "$file" > /dev/null
   done
   chmod 0400 "$part"; sync "$part"
   mv "$part" /etc/hub/age.key'
   ```

5. `make server-apply` phải xanh và chỉ còn in một khoá.

`make server-apply` chạy lúc nào trong quy trình cũng được: nó chỉ cần khoá trong `.sops.yaml` **có trong** các khoá của VPS.

**Khoá cũ bị lộ thì khác.** Khoá cũ vẫn mở được mọi bản cũ trong lịch sử git, nên đổi khoá không cứu được gì nếu không đổi giá trị:

- Làm bước 1 và 2 ở trên, và trong **cùng commit** đó xoay mọi bí mật theo `secrets-leak.md`.
- Sau khi bản đó lên, **đừng rollback** về bản trước: nó mang lại mật khẩu đã lộ. Cần quay về thì sửa rồi merge bản mới.
- Giữ khoá cũ trên VPS tới bước 4 không làm lộ thêm gì. Lộ vì VPS bị chiếm thì dựng máy mới, đừng đổi khoá trên máy cũ.
