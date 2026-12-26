# Task 8: diễn tập trên máy ảo (25/12/2026)

Ubuntu 24.04 trong QEMU, 2 CPU, 3 GB RAM. Image thật, kéo từ GHCR (cùng digest với bản phát hành `62e7864`), đưa qua một registry trong máy ảo. Bí mật,
khoá age và chứng chỉ là đồ tạm, đã xoá. Lệnh chạy từ WSL là đúng các lệnh `make` trong runbook.

| Bước | Kết quả |
|---|---|
| `make vm-check` | 7 passed (400.76s): quét 65535 cổng chỉ thấy 80, 443; chạy lần hai không đổi gì; khởi động lại Docker và máy thì luật vẫn còn |
| Deploy đầu tiên, do systemd timer tự chạy | 11 container lên, khoảng 1,5 phút khi image đã có sẵn trong registry; máy dùng 1,3 GB RAM |
| Bản phát hành thật từ GHCR khi chưa có file bí mật | dừng trước khi đổi gì |
| Đăng nhập | chưa bật 2FA: 403; chỉ mật khẩu: 401; đủ mã: 200; dùng lại mã: 401; mã khôi phục: 200, lần hai 401 |
| Bản lỗi (image `web` sai) | backup, phát hiện `web` unhealthy, tự về bản trước, đánh dấu `failed`; `/hub/` vẫn 200 sau đó |
| Mất điện giữa deploy (`kill -9` QEMU) | máy lên sau 19 giây, tự làm lại và cài xong sau 99 giây |
| `make rollback` | 63 giây, cập nhật tạm dừng |
| `make backup-pull`, `make restore-drill` | 318 dòng, 1 tài liệu, khớp; 19 giây |
| `make restore` khi chưa bảo trì | bị từ chối |
| `make restore` khi bảo trì | 25 giây; ghi chú tạo sau backup biến mất, tài liệu khớp từng byte, 2FA cũ vẫn dùng được |
| Khởi động lại máy khi đang bảo trì; để bảo trì 200 giây | chỉ Postgres chạy, timer không bật lại gì |
| `make staging-reinstall` | 87 giây, hết bảo trì |

## Lưu ý
- Postgres khởi động lại vài giây ở mỗi lần deploy: đường dẫn mount nằm trong thư mục của từng bản, nên Compose tạo lại container.
- Container trong máy ảo không ra internet, nên `trading-worker` khởi động lại liên tục. Nhờ label `hub.deploy.optional` nó không làm hỏng deploy.
- `make orphan-files` không tính file chưa đủ một giờ tuổi. Câu in ra trước đây không nói điều đó.

## Chỉ kiểm được trên VPS
Tailscale (đăng nhập, đóng SSH công khai), DNS và Let's Encrypt, tin Telegram, IPv6, S3, lịch backup hằng ngày, RAM sau 24 giờ, `trading-worker` với giá thật.
