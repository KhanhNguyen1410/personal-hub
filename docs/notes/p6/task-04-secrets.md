# Task 4: bí mật của staging

## Cách dùng
- Tạo, xoay, đổi khoá: `docs/runbooks/rotate-secrets.md`. Lộ: `docs/runbooks/secrets-leak.md`.
- Còn chờ: khoá age của Khánh và của VPS. Chưa có thì `make staging-secrets` dừng; repo chưa có `staging.enc.yaml`.

## Dạng file
```
env:                {HUB_...: <giá trị>}      # biến cho Compose
core_signing_keys:  {<kid>: <PEM>}            # mỗi khoá là một file <kid>.pem trong HUB_CORE_KEYS_DIR
```
Giải mã trên VPS: `sops decrypt --output-type json deploy/secrets/staging.enc.yaml`, khoá riêng chỉ qua `SOPS_AGE_KEY_FILE`.

## Lưu ý
- `sops` chạy bằng image chính thức, ghim digest. `age` không có image chính thức: `deploy/docker/age.Dockerfile` tải bản phát hành và kiểm SHA-256 mà GitHub công bố. Chỉ có bản amd64.
- Lần chạy đầu chỉ cần khoá công khai. Thêm hay đổi giá trị sau đó cần khoá riêng, vì sops phải tính lại MAC.
- `sops set` giữ nguyên byte của các dòng khác, nên diff chỉ hiện tên vừa đổi. Đừng giải mã rồi mã hoá lại cả file.
- sops **không** mã hoá chuỗi rỗng. Hook coi đó là giá trị chưa mã hoá.
- Hook `encrypted-secrets` còn chặn: comment đọc được, khoá YAML lặp, file không phải `*.enc.yaml`. CI chạy lại hook trên mọi file.
- `.gitignore` bỏ qua mọi thứ khác trong `deploy/secrets/`, nên `git add` file rõ bị từ chối ngay, trước cả hook.
- Thêm biến `HUB_*` vào Compose mà không khai là bí mật hay không: `test_every_secret_the_staging_compose_reads_is_generated` đỏ. Khi có `staging.yaml`, thêm file đó vào test.
- Giá trị nhập tay có thể chứa `$`: nơi ghi ra file env cho Compose phải đặt trong nháy đơn, nếu không Compose sẽ thay biến.
