# Task 1: Việc mang sang từ P0 · Những điều cần lưu ý

Code: `libs/hub_common/src/hub_common/db/`, `deploy/compose/postgres/provision-db.sh`, `tools/hub_tools/src/hub_tools/pytest_no_skip.py`
Kiểm tra: `make check`, `make up`, `make db-provision`, `make smoke`

## Cần lưu ý

1. **Hai timeout khác nhau.** `statement_timeout` do Postgres huỷ query; `command_timeout` do asyncpg bỏ chờ
   (đặt lớn hơn 1 s để lỗi của server đến trước). `pool_timeout` là chờ mượn connection khi pool đầy.
2. **Plugin no-skip** nạp qua `addopts` (`-p hub_tools.pytest_no_skip`). Skip thật làm session exit 1;
   `xfail` không bị tính (có `wasxfail`).
3. **`provision-db.sh`:** tên service phải khớp `^[a-z][a-z0-9_]{0,30}$` và được kiểm trước mọi thay đổi;
   role không connect được `postgres`/`template1`; schema tạo tay từ trước được chuyển owner cho role.
4. **`env` trong test:** option (`-u`) phải đứng trước các phép gán `VAR=value`.
5. **Bit thực thi** của `provision-db.sh` đọc từ git index (`git ls-files -s`), mode `100755`.

## Còn lại
- `pyproject.toml` `disable_warnings = ["module-not-imported"]` giữ nguyên, bỏ ở Task 4.
