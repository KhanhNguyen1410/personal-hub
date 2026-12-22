# P4 Task 0: harness P4 và rút phần DB chung

## Cách dùng
- `env.py` của service mới: 3 dòng, `run_migrations(schema="trading", target_metadata=None)` (import từ `hub_common.db.migrations`).
- `conftest.py` integration của service mới: `migrated_service_database("trading", postgres, MIGRATIONS_DIR)` và `service_database(...)`
  từ `hub_tools.testing.service_db`. `PASSWORDS` trong `hub_tools.testing.postgres` đã có `trading`.
- `migrated_service_database` tự dựng `Config()` với `script_location`, không cần `alembic.ini`.

## Chỗ dễ sai
- `.importlinter` có đúng một ngoại lệ `hub_tools.testing.service_db -> hub_common.db`. Đừng mở rộng.
- `hub_common` không khai báo `alembic` trong `pyproject.toml` (chỉ service khai báo); `migrations.py` chỉ được import từ `env.py`.
- Luật deny Bash đọc `var/secrets` chỉ chắn các lệnh liệt kê; kiểm tồn tại bằng `test -f` vẫn chạy được (có chủ ý).
- `make format` đã định dạng lại các khối code Python trong `docs/plan-p4.md` (lint đỏ từ lúc commit plan); không đổi nội dung.

## Giới hạn
- Chưa có test chứng minh Claude Code thật sự từ chối đọc; test chỉ kiểm có luật trong settings.
