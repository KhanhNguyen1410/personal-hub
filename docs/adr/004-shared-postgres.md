# ADR-004: Một Postgres chung, mỗi service một schema và một role

- Trạng thái: chấp nhận (2026-12-16)

## Bối cảnh

Ngân sách RAM cho Postgres là 512 MB (spec §8), nhưng dữ liệu của các service phải cách ly (§12.2),
và tổng pool kết nối phải nhỏ hơn `max_connections`.

## Quyết định

- Một database `hub`. Mỗi service `<svc>` có schema `<svc>` và role `<svc>_svc` làm chủ schema đó.
- `PUBLIC` bị thu hồi toàn bộ quyền trên database `hub` và schema `public`.
- `deploy/compose/postgres/provision-db.sh` tạo schema và role; chạy lại được (`make db-provision`).
- Ở P0, role của service dùng cho cả app lẫn migration. Tách role migration khi lên production
  (xem lại ở P6). **Dời sang P8 (2026-12-23, P6 Task 0):** staging chỉ có một người dùng và dữ liệu thử; tách role đổi chủ sở
  hữu mọi bảng và mọi job migration, đúng lúc P6 đang dựng deploy và rollback lần đầu. Rủi ro chấp nhận tới P8: service bị
  chiếm thì sửa được schema và `audit_log` của chính nó, không sang được schema khác.
- Temporal dùng role `temporal` và hai database riêng (`temporal`, `temporal_visibility`), thêm ở P3 (ADR-009).

## Ngân sách kết nối

| Phần | Connection |
|---|---|
| 8 process app × (`pool_size` 5 + `max_overflow` 2) | 56 |
| Temporal (dự trù) | 40 |
| Còn lại cho admin và giám sát | 54 |
| `max_connections` | 150 |

Đo lại ở P3.

### Số đo thật ở P2 (2026-12-21, `pg_stat_activity` sau `make e2e`, 2 service có DB)

| Role | Connection |
|---|---|
| `core_svc` | 1 |
| `learning_svc` | 3 |
| `postgres` (provision/admin) | 2 |
| Tổng | 6 / `max_connections` 150 |

Pool chỉ mở thêm khi có truy cập đồng thời; e2e tuần tự nên `learning` dừng ở 3. Trần lý thuyết 7 mỗi process
(5 + 2) vẫn là con số để lập ngân sách; số đo cho thấy còn rất xa trần.

### Số đo P3 (2026-12-22, `pg_stat_activity`, stack `web learning engine` rảnh)

| Role / database | Lúc vừa `up` (sau smoke) | Sau 5 phút |
|---|---|---|
| `core_svc` / `hub` | 1 | 1 |
| `learning_svc` / `hub` | 1 | 1 |
| `postgres` / `hub` (lệnh đo) | 1 | 1 |
| `temporal` / `temporal` | 24 | 24 (idle) |
| `temporal` / `temporal_visibility` | 5 | 5 (idle) |
| Tổng | 32 | 32 / `max_connections` 150 |

Temporal giữ 29 connection khi rảnh, dưới ngưỡng 30 nên giữ pool như plan (`SQL_MAX_CONNS` 10, `SQL_VIS_MAX_CONNS` 5).
24 > 10 cho thấy mỗi service trong tiến trình Temporal (frontend, history, matching, worker) có pool riêng: trần lý
thuyết là 4 × (10 + 5) = 60, không phải 40 như dự trù. Ngân sách sửa lại: app 56 + Temporal 60 = 116, còn 34 cho admin
và giám sát, vẫn dưới 150. Nếu thêm service có DB (P4, P5) làm tổng vượt, hạ `SQL_MAX_CONNS` xuống 5 trước.

### Số đo P3 sau nghiệm thu (2026-12-22, Task 9, sau `make engine-smoke`)

| Role / database | Connection |
|---|---|
| `temporal` / `temporal` | 24 |
| `temporal` / `temporal_visibility` | 4 |
| `core_svc` / `hub` | 3 |
| `learning_svc` / `hub` (API + worker) | 3 |
| `postgres` | 2 |
| Tiến trình nền của Postgres | 6 |
| Tổng | 36 / `max_connections` 150 |

Worker `learning` thêm một process có pool (trần 7) nhưng chỉ dùng khi workflow chạy. Ngân sách 116 vẫn đúng.

### Số đo P4 (2026-12-23, stack `web learning engine trading` + worker thế thân, sau `make smoke`)

| Role / database | Connection |
|---|---|
| `temporal` / `temporal` | 24 |
| `temporal` / `temporal_visibility` | 4 |
| `trading_svc` / `hub` (API + worker thế thân) | 3 |
| `learning_svc` / `hub` | 2 |
| `core_svc` / `hub` | 1 |
| `postgres` (gồm lệnh đo) | 2 |
| Tổng | 36 (dòng có role) / `max_connections` 150 |

Pool `trading`: giữ mặc định `pool_size` 5 + `max_overflow` 2 mỗi process (API và worker), đã nằm trong ngân sách
8 process app. Worker thật chưa chạy được (key testnet bị từ chối) nên connection của nó là số của bản thế thân;
đo lại cùng lúc với RAM khi có key. `telegram-bot` không có DB.

### Số đo P5 (2026-12-23, stack `personal-hub-obs` sau `make obs-smoke`, worker `trading` thật với sàn giả)

| Role / database | Connection |
|---|---|
| `temporal` / `temporal` | 24 |
| `temporal` / `temporal_visibility` | 5 |
| `trading_svc` / `hub` (API + worker) | 2 |
| `learning_svc` / `hub` | 1 |
| `core_svc` / `hub` | 1 |
| `postgres` (lệnh đo) | 1 |
| Tổng | 34 (dòng có role) / `max_connections` 150 |

Cụm quan sát không nối Postgres. Ngân sách 116 giữ nguyên.

## Hệ quả

- Thêm service: thêm tên vào `HUB_DB_SERVICES` và biến `HUB_DB_PASSWORD_<SVC>` (trong `.env` và
  `compose.yaml`), rồi `make db-provision`.
- Một Postgres chết thì mọi service dừng.
- Cách ly ở mức quyền trong database, không ở mức tài nguyên: một service query nặng vẫn làm chậm
  service khác.

## Phương án đã loại

- **Mỗi service một container Postgres:** tốn RAM.
- **Một role chung:** mất cách ly.
