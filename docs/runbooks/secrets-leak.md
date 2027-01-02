# Runbook: khi lộ bí mật

Repo công khai và git giữ mãi bản mã hoá cũ. Xoá commit hay mã hoá lại file **không** cứu được gì: phải đổi giá trị.

## Lộ một giá trị (dán nhầm vào chat, log, commit chưa mã hoá)

1. Xoay đúng giá trị đó theo `rotate-secrets.md`. Token bên thứ ba: thu hồi ở bên đó trước.
2. Khoá ký JWT: xoay **hai lần liền** để khoá lộ bị xoá, deploy một lần, chấp nhận mọi người đăng nhập lại.
3. Xem audit log của `core` từ lúc lộ: đăng nhập lạ, client lạ.

## Lộ một khoá age (máy hoặc VPS bị chiếm)

Coi như lộ **mọi** giá trị từng mã hoá cho khoá đó. Làm theo thứ tự:

1. Tạo khoá age mới cho bên bị lộ. Máy của bạn: đổi tên file khoá cũ (đừng xoá, bước 3 còn cần), rồi `make age-key`.
   VPS: **thêm** khoá mới, chưa bỏ khoá cũ (`rotate-secrets.md`, mục đổi khoá của VPS).
2. Thay khoá công khai trong `.sops.yaml`.
3. `make staging-recipients`. Nếu khoá bị lộ là khoá của bạn, lần này phải chỉ vào khoá cũ:
   `SOPS_AGE_KEY_FILE=<file khoá cũ> make staging-recipients`.
4. Xoay tất cả, vì bước 3 không làm bản cũ trong git khó đọc hơn. Khoá ký JWT chạy lệnh thứ hai để xoá hẳn khoá cũ:

   ```
   make staging-secrets rotate="HUB_POSTGRES_SUPERUSER_PASSWORD HUB_DB_PASSWORD_CORE HUB_DB_PASSWORD_LEARNING HUB_DB_PASSWORD_TRADING HUB_DB_PASSWORD_OPS HUB_DB_PASSWORD_TEMPORAL HUB_CORE_MFA_KEY HUB_SERVICE_SECRET_LEARNING_WORKER HUB_SERVICE_SECRET_TRADING_WORKER HUB_SERVICE_SECRET_OPS_WORKER core_signing_keys"
   make staging-secrets rotate=core_signing_keys
   ```

5. Nhập lại bí mật bên thứ ba bằng `enter=`, sau khi đã thu hồi cái cũ.
6. Commit, deploy, làm cột "Sau khi deploy" trong `rotate-secrets.md` cho từng loại, gồm đăng ký lại 2FA.
7. Xoá khoá age cũ khỏi máy và trình quản lý mật khẩu. Backup cũ mã hoá cho khoá đó cũng coi như đọc được: xoá hoặc cất nơi khác.

VPS bị chiếm thì dựng máy mới, đừng dọn máy cũ.

## Mất khoá age (không lộ)

- Mất một trong hai: khoá còn lại vẫn mở được. Đổi khoá theo `rotate-secrets.md`.
- Mất cả hai: xoá `staging.enc.yaml`, điền khoá mới, chạy `make staging-secrets`, rồi làm như xoay tất cả.
