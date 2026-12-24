# Task 8: tám phát hiện của review

Cách dùng: `docs/runbooks/restore.md`, `deploy-staging.md`, `rotate-secrets.md`.

| # | Phát hiện | Sửa |
|---|---|---|
| 1, 2 | Đang tạm dừng, timer vẫn bật lại service giữa lúc khôi phục; backup dump database đang dở; khôi phục xong không lệnh nào chạy migration | Chế độ **bảo trì**, tách khỏi `paused`: `staging-maintenance`, `staging-reinstall`. `make restore env=staging` hỏi máy chủ hai lần (đầu, và sau diễn tập) |
| 3 | `fresh` làm deploy bỏ backup dù đã có user | Chỉ bỏ khi chưa bản nào thành công **và** Postgres trả lời là chưa có user. Không hỏi được thì dừng |
| 4 | Đổi khoá age của VPS mất đường rollback | File khoá chứa nhiều khoá; role so "có trong"; lệnh thêm và bỏ khoá trong runbook là nguyên tử và có test chạy đúng khối lệnh đó |
| 5 | Container đi được vào Tailscale | Hai luật `drop` trước `accept` |
| 6 | Backup database không có bảng vẫn xanh | `BackupError` trước khi lưu và trước khi dọn bản cũ |
| 7 | `backup-pull` tin tên file của VPS | Bỏ tên ở tương lai quá 10 phút và cảnh báo; mỗi lần xoá tối đa 3 bản |
| 8 | `HTTPException` làm script chết | Bắt ở health check và ở gửi tin |

## Lưu ý
- Cờ bảo trì là file `maintenance` trong `work_dir` của **backup**, không nằm trong `state.json`: cả hai script đều biết chỗ đó, và state hỏng không làm mất
  cờ. Không đọc được thư mục thì là lỗi, không phải "không bảo trì".
- Thứ tự lúc vào: ghi cờ → chờ khoá của backup → dừng container. `hub_backup` xem cờ **sau khi** giữ khoá, nên không có khe hở.
- Thứ tự lúc ra: migration → start → health → lưu state → gỡ cờ. Mất điện ở đâu cũng chỉ cần chạy lại `reinstall`.
- `reinstall` hỏng thì dừng lại các service: database có thể sắp được khôi phục lần nữa, không nên nhận thêm dữ liệu.
- Bảo trì chỉ dừng container, không tạo hay bật Postgres.

## Chưa kiểm
- VPS, máy ảo (test `vm` mới viết, chưa chạy), SSH và `sudo` thật cho các lệnh mới, reboot thật trong lúc bảo trì, đổi khoá trên máy thật.
- Kẻ chiếm VPS vẫn đặt được backup giả ngày hôm nay. Giới hạn 3 bản mỗi lần chỉ cho thời gian để nhận ra; `make restore-drill` hằng tháng mới phát hiện.
