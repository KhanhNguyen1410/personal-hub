# Task 5: Postgres với role riêng · Những điều cần lưu ý

Code: `deploy/compose/` · Test: `libs/hub_common/tests/{integration,smoke}/` · ADR: `docs/adr/004-shared-postgres.md`
Kiểm tra: `make check`, `make up`, `make smoke`

## Dùng thế nào

| Lệnh | Việc |
|---|---|
| `make up` | chạy Postgres ở `127.0.0.1:15432`, chờ healthy |
| `make db-provision` | tạo schema/role còn thiếu, cập nhật mật khẩu; không xoá gì |
| `make down` | dừng, giữ dữ liệu |
| `make db-reset` | **xoá toàn bộ dữ liệu** |
| `make smoke` | cần stack đang chạy, đọc `.env` |

Thêm service: thêm tên vào `HUB_DB_SERVICES`, thêm `HUB_DB_PASSWORD_<SVC>` vào `.env`, `.env.example`
**và `compose.yaml`** (compose chỉ truyền biến được liệt kê), rồi `make db-provision`.

## Cần lưu ý

1. **Tên Compose project là `personal-hub-dev`,** không phải `personal-hub` như plan. Máy đã có project
   `personal-hub` (một thư mục khác trên Windows, Postgres 16 + Redis); trùng tên thì `make up`
   tạo lại container của nó. Volume của dự án này là `personal-hub-dev_postgres_data`.
2. **Script init chỉ chạy khi volume trống.** Nếu nó lỗi giữa chừng, lần `up` sau vẫn healthy nhưng
   thiếu role. Sửa bằng `make db-provision`.
3. **Đổi `HUB_POSTGRES_SUPERUSER_PASSWORD` hoặc `HUB_DB_NAME` không có tác dụng** trên volume đã có dữ liệu.
4. **Bỏ service khỏi `HUB_DB_SERVICES` không xoá** role và schema.
5. **Mật khẩu chứa `$`** trong `.env` bị Compose nội suy; bọc nháy đơn hoặc tránh ký tự này.
6. **Script phải giữ LF và quyền chạy** (`100755` trong Git). Không có quyền chạy thì entrypoint `source`
   nó, và `set -euo pipefail` lan sang entrypoint.
7. **testcontainers lưu volume theo host path:** mount cùng một file vào hai chỗ thì chỉ còn chỗ sau,
   nên fixture chỉ mount vào `initdb.d`. Đường dẫn `/usr/local/bin` được kiểm bằng `make db-provision`.
8. **Test fail khi Docker tắt** (không skip). `make test` và `make check` từ nay cần Docker.

## Giới hạn còn lại

- Role service vẫn connect được vào database mặc định `postgres` (quyền mặc định của `PUBLIC`); trong đó
  không có dữ liệu của dự án. Chưa thu hồi, chưa test.
- Nếu `ALTER ROLE ... PASSWORD` lỗi, Postgres có thể ghi cả câu lệnh (gồm mật khẩu) vào server log.
- App và migration dùng chung role (xem lại ở P6).
- Smoke chỉ kiểm quyền chéo với một cặp (`learning` → `core`); ma trận đầy đủ ở integration test.
