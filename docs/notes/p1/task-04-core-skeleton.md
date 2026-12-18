# Task 4: Khung service `core` · Những điều cần lưu ý

Code: `services/core/` · Fixture Postgres dùng chung: `tools/hub_tools/src/hub_tools/testing/postgres.py`
Kiểm tra: `make check`, `make build`, `make up`, `make smoke`

## Cần lưu ý
1. **`create_app` tạo engine ngay, không trong lifespan.** `httpx.ASGITransport` không chạy lifespan nên test sẽ không có
   engine. Engine chỉ kết nối khi dùng lần đầu; lifespan chỉ `dispose()` lúc tắt. Test tự dispose qua `app.state.engine`.
2. **Migration chạy bằng `asyncio.run` trong `env.py`**, nên test migration là hàm sync (gọi từ hàm async sẽ lỗi
   "loop already running"). Test truyền settings qua `config.attributes["database"]`; CLI và Compose đọc `HUB_DB_*`.
3. **`alembic_version` nằm ở schema `core`** (`version_table_schema`). `core_svc` không có quyền ở `public`, nên thiếu
   dòng này thì migration fail với "permission denied for schema public".
4. **Offline migration bị chặn** (`SystemExit`): nó cần đưa mật khẩu vào file `.sql`.
5. **Dockerfile `--no-editable`**: bản editable trỏ về `/app/libs/...`, stage cuối không có thư mục đó. Stage cuối chỉ chép
   `.venv`, `alembic.ini`, `migrations/`.
6. **Compose không cần sửa `.env`**: `HUB_CORE_PUBLIC_ORIGIN` và `HUB_CORE_ISSUER` có mặc định `http://localhost`; Task 5
   (gateway) mới cần đổi.
7. **import-linter**: `include_external_packages` là tuỳ chọn ở mục `[importlinter]`, không đặt trong contract được.
   Module không tồn tại trong contract thì báo lỗi, nên `hub_common.auth` (Task 6) và `hub_common.testing` chưa có trong
   contract `no-test-helpers-in-production`; **thêm vào lúc tạo chúng** (ghi chú ngay trong `.importlinter`).
8. **`hub_tools.testing.postgres` không import `hub_common`** (contract độc lập). Chờ provision xong bằng `psql` chạy
   trong container thay vì engine của `hub_common`; `hub_tools` giờ khai báo `pyyaml` và `testcontainers`.
9. **Healthcheck dùng `python -c` + `urllib`**: image `slim` không có `curl`. `urlopen` ném exception khi 503 nên
   exit code khác 0.

## Lệch so với plan
- `readiness_timeout_seconds` thêm vào `CoreSettings` (plan cố định 2 s; thành cấu hình để test).
- `ruff format` sửa một code block trong `docs/notes/p1/task-03-web-log.md` (lỗi format còn sót từ Task 3).
