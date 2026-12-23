# Task 3: metric nội bộ

## Cách dùng
- Bật: `HUB_OBS_METRICS_PORT=9464` (mọi process), `HUB_OBS_TEMPORAL_METRICS_PORT=9465` (worker). Không đặt thì không mở cổng.
- Metric mới của service: khai ở `adapters/metrics.py`, tăng ở adapter, không bao giờ ở `application/` hay `domain/`.
- Label chỉ lấy từ một tập đóng. Không dùng id, path thật, tên người dùng.

## Lưu ý
- `hub_trading_last_sync_timestamp_seconds` bằng **0** cho tới lần sync thành công đầu tiên sau khi process khởi động. Rule
  `SyncStale` (Task 5) phải xử lý: `time() - 0 > 300` đúng ngay từ giây đầu. Container `trading` (API) cũng có gauge này, luôn bằng 0.
- `hub_auth_rejections_total` chỉ đếm token sai (401) và thiếu scope (403). Sai mật khẩu nằm ở `hub_auth_events_total{event="login_failed"}`.
- `login_failed` được đếm cả khi ghi audit log thất bại (đếm trước, ghi sau).
- `FanoutNotifier.failures` và `TemporalApprovalSignaler.failures` đã bỏ; log `notify_failed`, `approval_signal_failed` không còn trường `failures`.
- `/health/*` vẫn có trong histogram; dashboard nên lọc `route!~"/health.*"`.
