# Task 6: ba dashboard, mã yêu cầu ở FE

## Cách dùng
- `make up profile="... observability"`, mở `make grafana`. Ba dashboard: "Hub · Tổng quan", "Hub · Trading worker", "Hub · Một request".
- Có mã yêu cầu (Hub hiện dưới lỗi kill switch, hoặc trong body lỗi `request_id`): mở "Một request", dán vào ô "Mã yêu cầu". Chưa có
  `trace_id` thì bấm trace ở bảng giữa.
- Dashboard nằm ở `deploy/monitoring/grafana/dashboards/*.json`, **không lưu được từ UI**. Muốn sửa: sửa JSON (hoặc chỉnh trên UI,
  "Export" rồi chép về), khởi động lại `grafana`. Giữ `uid` và tên biến: link cảnh báo trỏ vào đó, `test_dashboards.py` so hai bên.

## Ảnh trên stack thật
`hub-overview.png`, `hub-trading-worker.png`, `hub-request.png`. Lỗi trong ảnh là cố ý: dừng `postgres` rồi đăng nhập (500).

## Task 7 phải kiểm
- **`hub-trading-worker` chưa từng có dữ liệu của chính `trading-worker`**: stack dev không được bật worker, mọi panel trống là đúng. Truy vấn
  mới được thử bằng cách thay tên bằng `learning-worker`: `up`, tuổi (theo nhánh `process_start_time_seconds`), p95 activity, RSS có dữ liệu.
  Task 7 kiểm cả sáu panel trên stack smoke, gồm `hub_trading_last_sync_timestamp_seconds` và `temporal_activity_execution_failed`
  (hai tên này chưa thấy số thật; counter lỗi của Temporal chỉ xuất hiện sau lần lỗi đầu).
- Link trong tin cảnh báo mở đúng dashboard với đúng biến.

## Lưu ý
- **Lỗi 5xx đầu tiên của một route không hiện trên đồ thị.** Chuỗi `status="500"` sinh ra với giá trị 1, `rate()` của chuỗi mới bằng 0. Đã
  thấy thật: counter = 1, đồ thị 0%. Từ lỗi thứ hai thì hiện. Cảnh báo `ErrorWithRequestId` đi từ log nên vẫn bắn ở lỗi đầu.
- Trace lỗi và log nối hai chiều: dòng log → "Xem trace"; span → "Related logs" (mở tab mới).
- Stack dev đang chạy mà Alertmanager bị dừng thì "Service còn sống" báo nó "Chết" và `ObservabilityDown` bắn sau 5 phút: đúng.
- `crypto.randomUUID` chỉ có trên HTTPS hoặc localhost. Mở Hub bằng HTTP qua IP thì mọi request lỗi.
