# Task 1: khung service `trading`

## Cách dùng
- `make up profile="web learning trading"`, restart `core` (registry chỉ đọc lúc khởi động), `make seed-dev-user` (thêm 3 scope trading), `make smoke`.
- API hiện có: `/manifest` (nội bộ), `/health/*`, `GET /v1/status` (scope `trading:read`).

## Lưu ý
- `/v1/status` là route thêm ngoài brief: skeleton chưa có route nghiệp vụ, mà smoke "401 khi không token" cần một route có auth. Task 6 thay bằng `/v1/trades`.
- Icon `chart-candle` chưa có trong FE (không có icon map); menu vẫn hiện, FE module ở Task 9.
- Chưa có `trading-worker` và Docker secret: thuộc Task 5/8. Container `trading` (API) không có API key.
- `make seed-dev-user` chỉ tạo/cập nhật user dev; client `trading-worker` và scope `trading:kill` của `telegram-bot` ở Task 8/9.
- RAM `trading` idle: 88 MiB / 128 MiB (mem_limit 128m).
- `max_margin_fraction` mặc định viết `Decimal("0.2")` (= 0.20) vì ruff FURB157.

## Giới hạn còn lại
- Migration 0001 trống; bảng nhật ký ở Task 6.
