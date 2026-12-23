# Task 2: trace

## Cách dùng
- Service mới: `observe_process(ObservabilitySettings(), log_level=...)` ở đầu, `observe_app(app, engine)` cuối `create_app`, gọi hàm
  trả về khi tắt. Worker: `observe_process` trong `main`, `instrument_engine(engine)` khi tạo engine.
- Không đặt `HUB_OBS_TRACES_ENDPOINT` thì không gửi gì ra ngoài; log vẫn có `trace_id`.
- Gọi API bên thứ ba: viết span tay như `BybitClient.send`, chỉ với method, path, status.

## Lưu ý
- Collector im lặng: `processor.shutdown()` của SDK chờ tới 30 s. `stop` của ta chỉ chờ 2 s rồi bỏ span còn lại.
- Log lỗi export của OTel bị hạ xuống `warning`: Collector chết đã có cảnh báo riêng (Task 5).
- Đổi tên activity hay route là đổi tên span; dashboard và rule nào lọc theo tên thì phải sửa theo.

## RAM (MiB, `docker stats` sau `smoke` + `engine-smoke`)

| Process | P4 | Task 1 | Task 2 | Trần cũ → mới |
|---|---|---|---|---|
| core | 117 | 124 | 125 | 256 |
| learning | 117 | 122 | 131 | 160 → 192 |
| trading | 104 | 131 | 125 | 160 → 192 |
| learning-worker | 123 (lúc rảnh) | 90 | 68 (vừa khởi động lại) | 160 → 192 |
| trading-worker | không chạy (không có key) | – | RSS lúc import: 118 → 123 | 160 → 192 |
| telegram-bot | 118 (số P3) | – | RSS lúc import: 194 → 223 | 160 → 192 |

Hai dòng cuối đo bằng RSS sau `import` trên máy host, chỉ dùng để thấy phần tăng thêm; đo thật ở Task 7.
