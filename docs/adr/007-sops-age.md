# ADR-007: Bí mật của staging mã hoá bằng SOPS + age, nằm trong repo

- Trạng thái: chấp nhận (2026-12-23, P6 Task 0)

## Bối cảnh

Staging cần mật khẩu DB, khoá ký JWT, khoá 2FA, secret của service client, token bot cảnh báo. Spec §12.3 yêu cầu mã hoá
bằng SOPS và có quy trình xoay. Repo công khai, chỉ một người vận hành, VPS phải tự giải mã được lúc deploy.

## Quyết định

- Một file `deploy/secrets/staging.enc.yaml`, mã hoá bằng `sops` 3.13.3 với `age` 1.4.0. Tên biến đọc được, giá trị thì không.
- **Hai người nhận:** khoá age của Khánh (để sửa, xoay) và khoá age của VPS (để giải mã lúc deploy). Khoá riêng không bao giờ
  vào repo; khoá của Khánh có bản sao trong trình quản lý mật khẩu.
- VPS giải mã vào `/run` (RAM), không ghi bản rõ xuống đĩa.
- Giá trị do máy sinh ngẫu nhiên rồi mã hoá ngay; lệnh chỉ in tên biến.
- Có kiểm tra tự động chặn commit file chưa mã hoá trong `deploy/secrets/`.

## Hệ quả

- Lịch sử git giữ mãi bản mã hoá cũ. **Lộ một khoá age thì coi như lộ mọi bí mật từng mã hoá cho nó**: phải xoay từng giá
  trị, không chỉ mã hoá lại file.
- Mất cả hai khoá thì mất bí mật, gồm cả khoá 2FA (phải đăng ký lại thiết bị) và khoá mã hoá backup.
- Đổi bí mật là một commit, nên có lịch sử và đi cùng đường deploy với code.

## Phương án đã loại

- **Vault hoặc trình quản lý bí mật trên cloud:** thêm một dịch vụ phải chạy và bảo vệ, quá nặng cho một người.
- **GitHub Secrets:** GitHub phải đẩy bí mật vào VPS, trái ADR-021 (GitHub không có quyền vào VPS).
- **Ansible Vault:** một mật khẩu chung cho mọi nơi, diff không đọc được tên biến nào đổi.
- **GPG thay age:** cùng kết quả nhưng quản lý khoá phức tạp hơn nhiều.
