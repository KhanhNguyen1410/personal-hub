# Runbook: tạo và xoay bí mật của staging

File: `deploy/secrets/staging.enc.yaml` (ADR-007). Tên đọc được, giá trị mã hoá. Mọi lệnh chỉ in tên.

> Các bước "trên VPS" giả định deploy tự động của P6 Task 6 đã có. Chưa có bước nào ở đây được chạy trên VPS thật.

## Lần đầu

1. `make age-key`: tạo khoá riêng ở `~/.config/sops/age/keys.txt`, in khoá công khai. **Chép file đó vào trình quản lý mật khẩu ngay.**
2. Trên VPS: `age-keygen -o <file khoá của VPS>`, lấy khoá công khai bằng `age-keygen -y <file đó>`. Khoá riêng không rời VPS.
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
| Bí mật bên thứ ba (token bot cảnh báo) | `make staging-secrets enter=<TÊN_BIẾN>`, dán giá trị khi được hỏi | thu hồi token cũ ở bên thứ ba |

Xoay nhiều cái một lần: `rotate="TÊN_1 TÊN_2"`.

### Mật khẩu superuser

`POSTGRES_PASSWORD` chỉ có tác dụng khi volume còn trống. Khi container đã nhận giá trị mới, chạy trong `psql -U postgres` của container:

```sql
\getenv password POSTGRES_PASSWORD
SET log_min_error_statement = panic;  -- câu lệnh lỗi không được ghi mật khẩu vào log
ALTER ROLE postgres PASSWORD :'password';
```

## Đổi khoá age (máy mới, VPS mới)

1. Sửa khoá công khai trong `.sops.yaml`.
2. `make staging-recipients` (cần khoá age riêng đang còn mở được file), rồi commit.

Khoá cũ vẫn mở được mọi bản **cũ** trong lịch sử git. Đổi vì lộ thì làm theo `secrets-leak.md`.
