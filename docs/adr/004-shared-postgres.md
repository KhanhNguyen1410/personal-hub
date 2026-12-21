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
  (xem lại ở P6).
- Temporal dùng database và role riêng, thêm ở P3.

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

## Hệ quả

- Thêm service: thêm tên vào `HUB_DB_SERVICES` và biến `HUB_DB_PASSWORD_<SVC>` (trong `.env` và
  `compose.yaml`), rồi `make db-provision`.
- Một Postgres chết thì mọi service dừng.
- Cách ly ở mức quyền trong database, không ở mức tài nguyên: một service query nặng vẫn làm chậm
  service khác.

## Phương án đã loại

- **Mỗi service một container Postgres:** tốn RAM.
- **Một role chung:** mất cách ly.
