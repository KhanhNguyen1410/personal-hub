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

## Lượt review thứ hai (24/12/2026, `28fe813..8c93dbd`)
Không có lỗi chặn merge; cả 8 lỗi cũ đã sửa đúng. Còn:

| Mục | Xử lý |
|---|---|
| Lối thoát "gỡ cờ rồi rollback" trong `restore.md` có thể cho health xanh trên schema thiếu, hoặc để staging tắt mà không báo | sửa runbook: hai trường hợp an toàn |
| Backup ở bước 1 có thể đẩy đi đúng bản định khôi phục | thêm bước 0 |
| Mất điện giữa `reinstall`: service tự bật lại dù còn cờ | đã sửa: timer dừng service khi thấy cờ |
| `reinstall` không biết `make restore` trước đó đứt giữa chừng | đã sửa: `restore` tạo database rỗng `hub_restore_unfinished`, xoá khi so xong; `reinstall` từ chối khi còn |
| Health không so revision Alembic, nên không thấy schema thiếu | đã sửa cho `reinstall migrate=no`. `make rollback` **không** kiểm: đó là lối thoát lúc sự cố, không nên có thêm chỗ hỏng; runbook nói khi nào được dùng |

## `/code-review high` cả nhánh (24/12/2026)
Năm mục, cả năm đã sửa. Ba mục trùng bảng trên, thêm:

- **Bybit mất mạng thì bản tốt bị đánh dấu lỗi.** `trading-worker` chủ ý thoát khi không đọc được giá, mà deploy đòi mọi container đứng yên. Giờ service có
  label `hub.deploy.optional: "true"` được bật sau cùng, không chờ; hỏng thì bot nhắn ⚠️, không rollback.
- **Đoán mã 2FA ở trang Bảo mật không báo cho chủ tài khoản.** Giờ gửi cùng thông báo như ở trang đăng nhập, và đếm vào metric.
