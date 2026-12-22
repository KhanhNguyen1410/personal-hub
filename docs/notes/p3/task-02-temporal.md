# P3 Task 2: Temporal trong Compose và `hub_common.temporal`

## Tên biến môi trường của `temporalio/server:1.33.0`
Image **không còn** `config_template.yaml` (từ 1.30 template nhúng trong `/usr/local/bin/temporal-server`; `render-config`
cần thư mục config nên không dùng được). Đã trích template từ binary ngày 2026-12-22. Nhánh `postgres12`:

| Biến | Mặc định | Đặt ở compose |
|---|---|---|
| `DB` | `cassandra` | `postgres12` |
| `POSTGRES_SEEDS`, `DB_PORT` | `""`, `5432` | `postgres`, `5432` |
| `POSTGRES_USER`, `POSTGRES_PWD` | `""` | `temporal`, `${HUB_DB_PASSWORD_TEMPORAL}` |
| `DBNAME`, `VISIBILITY_DBNAME` | `temporal`, `temporal_visibility` | như mặc định, ghi rõ |
| `SQL_MAX_CONNS`, `SQL_MAX_IDLE_CONNS`, `SQL_MAX_CONN_TIME` | 20, 20, 1h | 10, 10 |
| `SQL_VIS_MAX_CONNS`, `SQL_VIS_MAX_IDLE_CONNS` | 10, 10 | 5, 5 |
| `NUM_HISTORY_SHARDS` | 4 | 4 |
| `DYNAMIC_CONFIG_FILE_PATH` | `/etc/temporal/config/dynamicconfig/docker.yaml` | `/etc/temporal/hub/dynamicconfig.yaml` |
| `BIND_ON_IP` | entrypoint tự đặt IP container | – |
| `VISIBILITY_POSTGRES_{SEEDS,USER,PWD}`, `VISIBILITY_DB_PORT` | lấy theo biến default | – |
| `LOG_LEVEL` | `info` | – |

Admin-tools: `temporal-sql-tool` đọc `SQL_PLUGIN`, `SQL_HOST`, `SQL_PORT`, `SQL_USER`, `SQL_PASSWORD`, `SQL_DATABASE`;
schema ở `/etc/temporal/schema/postgresql/v12/{temporal,visibility}/versioned`. CLI `temporal` đọc `TEMPORAL_ADDRESS`.
Admin-tools là Alpine **không có bash**: `setup-schema.sh` phải là POSIX sh.

## Cách dùng
- `make up profile="web learning engine"`: thêm `temporal-schema` (job) → `temporal` → `temporal-namespace` (job) →
  `temporal-ui` (`http://127.0.0.1:8233`). `make engine-ui` in địa chỉ và lệnh SSH tunnel.
- Kiểm namespace: `docker compose ... run --rm --no-deps temporal-namespace temporal operator namespace describe --namespace hub`.
- Code: `from hub_common.temporal import TemporalSettings, connect, TemporalUnavailable`; retry ở
  `hub_common.temporal.retry` (`NO_RETRY`, `HTTP_CALL`, `DB_WRITE`, `PermanentActivityError`); `business_date` ở
  `hub_common.temporal.time`; `run_worker` ở `hub_common.temporal.worker`.
- Test workflow: dùng fixture `time_skipping_env` (import từ `hub_common.testing.temporal` trong `conftest.py`) và
  `pytestmark = pytest.mark.asyncio(loop_scope="session")`. Workflow dùng trong test phải nằm ở module import được bằng
  tên (thư mục `tests/support` có trong `pythonpath` và `mypy_path`): sandbox của SDK import lại module theo tên.
- `replay_directory(path, workflows)` fail khi thư mục rỗng.

## Chỗ dễ sai
- Một job không thể vừa dựng schema (trước server) vừa tạo namespace (sau server): Compose sẽ phụ thuộc vòng. Vì vậy
  có hai job dùng chung `setup-schema.sh schema|namespace`.
- Healthcheck của server: frontend bind IP của container, không phải 127.0.0.1 → `wget http://$(hostname -i):7243/api/v1/namespaces`
  (`$$` trong compose để Compose không nội suy).
- `make up --wait` lỗi nếu một job đứng một mình thoát; `temporal-ui` phụ thuộc `temporal-namespace` completed nên ổn.
- `Client.connect` không có timeout; `connect()` bọc `asyncio.timeout`. Lỗi kết nối của SDK là `RuntimeError`.
- `run_worker` gắn handler SIGTERM/SIGINT vào loop; test gửi SIGTERM cho chính pytest **sau** khi workflow xong
  (lúc đó chắc chắn handler đã gắn).
- Test server của SDK tải về `/tmp/temporal-test-server-sdk-python-1.38.0` (86 MB); CI tải lại mỗi lần chạy.
- `RetryPolicy` thiếu `maximum_attempts` = thử lại vô hạn. Lint `hub_tools.activity_retry_lint` quét mọi `src/`.

## Mount thư mục thay cho mount một file (dời từ Task 1)
- postgres: `./postgres:/docker-entrypoint-initdb.d:ro`; thư mục chỉ chứa `provision-db.sh` (Postgres chạy mọi
  `*.sh`/`*.sql` ở đó). `make db-provision` chạy `exec -w /docker-entrypoint-initdb.d postgres bash provision-db.sh`;
  bỏ bản mount ở `/usr/local/bin`.
- demo: `../demo:/etc/nginx/conf.d:ro`; `nginx.conf` alias `/etc/nginx/conf.d/manifest.json`.
- gateway: `../traefik:/etc/traefik/config:ro`, `--configFile=/etc/traefik/config/traefik.yaml`, provider đọc
  `/etc/traefik/config/dynamic`. Không mount vào `/etc/traefik` vì `certs` là mount thứ hai bên trong.
- Fixture testcontainers (`hub_tools.testing.postgres`) vẫn mount một file: container mới mỗi lần, không có rủi ro inode.

## Giới hạn
- Trần connection của Temporal là 60 (4 service × (10 + 5)), không phải 40 (ADR-004).
- Frontend chưa có auth/mTLS: an toàn chỉ vì 7233 không publish.
