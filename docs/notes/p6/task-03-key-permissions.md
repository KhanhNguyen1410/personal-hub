# Task 3 (phần làm trước): quyền của file khoá ký JWT

Phần Compose và Traefik của Task 3 chưa làm; đây chỉ là phần nằm trong `core`.

## Cách dùng
- `HUB_CORE_STRICT_KEY_PERMISSIONS=true`: `core` không khởi động nếu có file `*.pem` nào mà group hoặc other đọc, ghi hay chạy được. Mặc định `false`.
- Lỗi ghi tên file, mode hiện tại và việc phải làm (`chmod 0400`, đổi chủ file). Không ghi nội dung khoá.

## Lưu ý
- **`staging.yaml` phải đặt biến này thành `true`.** Quên thì `core` vẫn chạy với khoá mở: mặc định lỏng là để khoá dev 0644 còn dùng được.
- Container chạy uid 10001. File 0400 phải thuộc đúng uid đó, nếu không `core` báo `cannot read signing key`.
- Kiểm **mọi** file trong thư mục, không chỉ khoá đang ký: khoá cũ vẫn ký được token hợp lệ cho tới khi bị xoá.
- `make rotate-keys` và `ensure-keys` vẫn tạo file 0644, chỉ dùng cho dev. Staging lấy khoá từ file bí mật (Task 4), không gọi hai lệnh này.
- Chỉ kiểm lúc khởi động. Ai đổi mode sau đó thì lần khởi động sau mới thấy.
