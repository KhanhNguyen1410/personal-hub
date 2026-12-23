# Task 7: nghiệm thu trên stack giả

## Cách dùng
```
make down            # hai stack dùng chung cổng và subnet
make obs-up          # project personal-hub-obs: sàn và Telegram đều giả
make obs-smoke       # 4 kịch bản, khoảng 6 phút
make obs-down        # xoá cả dữ liệu của stack giả
```
`make obs-smoke via=telegram` gửi qua bot cảnh báo thật (cần hai file trong `var/secrets/`). Sau đó bấm link trong tin trên máy đang chạy
stack; Grafana của stack này: user `admin`, mật khẩu `obs-smoke-grafana`.

## Chưa làm, chờ Khánh
- **Bước 4** (`via=telegram`, bấm link trong tin): chưa chạy lần nào, chưa có token. Nhánh code riêng của `via=telegram` (không đọc nội dung
  tin) đã chạy qua ở chế độ giả, nhưng cấu hình Alertmanager thật với Telegram thật thì chưa.
- **Bước 5** (`telegram-bot` với token mới, duyệt trên điện thoại).
- **CI (bước 7):** đã viết, **chưa chạy trên GitHub** vì chưa push. Rủi ro còn lại: runner khác uid (đã xử lý bằng `HUB_*_UID`), thời
  gian kéo image quan sát, máy CI chậm hơn làm quá hạn 120 giây.

## Số đo (23/12/2026, MiB, `docker stats`, trần cũ)

| Container | Sau smoke | Rảnh 30 phút | Trần |
|---|---|---|---|
| core | 113 | 94 | 256 |
| learning | 129 | 113 | 192 |
| learning-worker | 133 | 123 | 192 |
| trading | 144 | 123 | 192 |
| trading-worker (worker thật, sàn giả) | 125 | 127 | 192 |
| gateway | 70 | 61 | 96 |
| temporal / temporal-ui | 192 / 28 | 191 / 25 | 384 / 128 |
| postgres | 158 | 110 | 512 |
| web / landing | 20 / 20 | 19 / 19 | 32 / 32 |
| **Cộng ứng dụng** | **1130** | **1005** | |
| grafana | 324 (84%) | 287 (75%) | 384 → **448** |
| prometheus | 151 (79%) | 126 (65%) | 192 → **224** |
| loki | 148 | 155 | 384 → **288** |
| tempo | 124 | 154 | 256 |
| otel-collector | 139 | 138 | 224 |
| alertmanager | 23 | 47 | 96 |
| **Cộng cụm quan sát** | **909** | **906** | 1536 |

**Sau khi chia lại** (smoke lần 4, đo ngay sau khi chạy xong): Grafana 312/448 (70%), Prometheus 127/224, Loki 144/288, Tempo 188/256
(73%), Collector 144/224, Alertmanager 27/96; không container nào restart. Chưa đo lại sau 30 phút rảnh với trần mới.

`telegram-bot` không chạy ở stack này (cần token). `docker stats` tính cả page cache: `anon`+`kernel` sau 30 phút thấp hơn (Grafana 168,
Prometheus 80); Loki, Tempo, Collector không có shell nên không đo được phần đó.

Connection Postgres sau smoke: `temporal` 29, `trading_svc` 2, `core_svc` 1, `learning_svc` 1, `postgres` 1 (lệnh đo) / 150.

## Điều đã gặp
- **Tempo bị OOM kill khi đọc trace** (exit 137, khoảng 50 lần đọc trace 1 KB). Go không biết trần container; `next_gc` 284 MiB > trần
  256. Có `GOMEMLIMIT` thì đọc 510 trace không restart. `docker inspect` báo `OOMKilled=false` sau khi container chạy lại: xem
  `docker events` hoặc `RestartCount`.
- **Quét bí mật khớp nhầm** 1135 chỗ, đều từ image bên thứ ba hoặc id ngẫu nhiên; xem ruling.
- **Phá thử** (bỏ `ActivityContextInterceptor`): bài chính đỏ ở bước 4, `an alert of <request_id>: nothing after 120 s`. Đã hoàn lại.
- Dashboard `hub-trading-worker` với worker thật (việc Task 6 để lại): smoke chỉ kiểm hai metric `up` và
  `hub_trading_last_sync_timestamp_seconds`; **chưa mở dashboard để xem từng panel**.
- `core` từng chạm đỉnh 256 MiB (`memory.peak`, gồm page cache), không restart. Đo lại nếu thấy `RestartCount` tăng.
