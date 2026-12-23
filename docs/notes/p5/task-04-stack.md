# Task 4: cụm quan sát trong Compose

## Cách dùng
- `make up profile="web learning engine trading observability"`; `make grafana` in địa chỉ. User `admin`, mật khẩu là
  `HUB_GRAFANA_ADMIN_PASSWORD` trong `.env` (`make setup` sinh ra).
- Tra một request: Grafana → Explore → Loki → `{service_name=~".+"} |= "<request_id>"` → "Xem trace".
- Service Compose mới: phải khai trong `observability.yaml` (test `ships_logs_through_fluentd` sẽ fail nếu quên). Process Python mới:
  thêm cả vào `hub_tools/monitoring_targets.py`.
- Sửa `traefik.yaml` thì sửa cả `traefik.observability.yaml`; có test so hai file.

## Lưu ý
- **Lệnh make chỉ nạp `compose.yaml` mà có `up`** (`make db-provision`, `make e2e-up`) sẽ tạo lại container không có phần quan sát.
  Sau đó chạy lại `make up profile="... observability"`. Test smoke của learning đã đổi sang `start` nên không bị; `testnet_stack.py`
  của trading vẫn dùng `up`: sửa trước khi chạy `make trading-smoke` cùng `observability` (chưa sửa vì chưa được chạy để kiểm).
- `docker compose up --wait` coi container không có healthcheck là xong ngay khi nó chạy. Loki, Tempo, Collector chết liên tục thì
  `make up` vẫn báo thành công; xem `up` trong Prometheus.
- Sau khi Collector khởi động lại, log có thể tới chậm (có lần > 10 giây) vì daemon của Docker phải nối lại.
- Grafana với mật khẩu rỗng (thiếu biến trong `.env`) có thể nhận mật khẩu mặc định; chạy `make setup` trước. Cổng chỉ mở ở loopback.
- Access log của Traefik ghi cả query của URL (`RequestPath`), và nay nằm 7 ngày trong Loki. Đừng bao giờ để token trong URL.
- Tắt Collector rồi `docker restart`/`stop` container ứng dụng: không treo (3,7 s và 0,7 s), nên không cần `fluentd-force-stop-async-send`.

## `docker compose config` khi không bật `observability`
So bản `config --no-interpolate` của `compose.yaml` (mọi profile) trước và sau task: **không khác dòng nào**. `make -n up profile="web trading"`
vẫn chỉ nạp `compose.yaml`.

## RAM (MiB, `docker stats`, sau `smoke` + `engine-smoke`, có export)

| Container | P4 | Task 4 | Trần | Trần / đo |
|---|---|---|---|---|
| core | 117 | 141 | 256 | 1,8 |
| learning | 117 | 137 | 192 | 1,4 |
| trading | 99 | 128 | 192 | 1,5 |
| learning-worker | 67 (lúc rảnh 123) | 97 | 192 | 2,0 |
| gateway | 50 | 74 | 96 | 1,30 |
| temporal, temporal-ui, postgres, web, landing | 358 | 279 | – | – |
| **Cộng phần ứng dụng** | **808** | **855** | | |
| grafana | – | 282 | 384 | 1,4 |
| tempo | – | 136 | 256 | 1,9 |
| loki | – | 99 | 384 | 3,9 |
| prometheus | – | 98 | 192 | 2,0 |
| otel-collector | – | 72 | 224 | 3,1 |
| **Cộng cụm quan sát** (chưa có Alertmanager) | – | **687** | 1440 | |

`gateway` sát quy tắc 1,3 lần, nhưng chỉ 43 MiB là `anon`, còn lại là page cache. Giữ 96 MB theo spec §8; đo lại ở Task 7.
