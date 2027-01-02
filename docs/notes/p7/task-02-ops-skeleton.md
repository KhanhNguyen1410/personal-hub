# Task 2: khung service `ops`

- **Đã làm:** service `ops` chạy sau gateway ở `/api/ops`, có `/manifest`, health probe, `GET /v1/health` (còn rỗng), migration gốc.
  Đã nối vào Compose (dev, quan sát, staging), Traefik, registry, CI, danh sách image và target Prometheus.
- **Kiểm:** `make test s=ops`; `make up profile="web learning engine trading ops"`; `make seed-dev-user`; `make smoke`.

## Dễ sai

- **Thêm service là sửa hơn 20 file ngoài service đó.** Các test canh (`test_ci_workflow`, `test_staging_compose`,
  `test_observability_compose`, `test_monitoring_targets`) sẽ đỏ nếu quên một chỗ.
- `HUB_OPS_WATCHED` là JSON (`["core","learning"]`), không phải danh sách cách nhau bằng dấu phẩy.
- `read_only: true` thì chỉ `/tmp` ghi được. Thư viện nào ghi cache ra chỗ khác sẽ lỗi lúc chạy, không lỗi lúc build.
- Registry chỉ đọc lúc `core` khởi động: thêm `ops` xong phải restart `core`.
- User dev tạo trước Task 2 chưa có `ops:read`: chạy lại `make seed-dev-user`, rồi đăng nhập lại để có token mới.
- Menu của `ops` đã hiện trên Hub nhưng trang thì tới Task 9 mới có.
- `test_staging_secrets_sops` và `test_restore_round_trip` không chạy song song được với nhau: lần thử đó đỏ vì
  `No such image`. Cả hai dùng chung một tag image age.
