# Task 4: `hub_common.db` · Những điều cần lưu ý

Code: `libs/hub_common/src/hub_common/db/` · Test: `libs/hub_common/tests/unit/test_db_*.py`
Kiểm tra: `make test s=hub_common`, `make check`

## Dùng thế nào

```python
engine = create_database_engine(DatabaseSettings())  # một lần cho mỗi process
...
await engine.dispose()  # khi tắt app
```

Đọc `HUB_DB_HOST`, `_NAME`, `_USER`, `_PASSWORD` (bắt buộc), và `_PORT`, `_POOL_SIZE`,
`_MAX_OVERFLOW`, `_CONNECT_TIMEOUT_SECONDS` (có mặc định). Không tự đọc file `.env`.
Giá trị ngoài khoảng (`pool_size` < 1, `max_overflow` < 0, timeout ≤ 0, port sai) bị từ chối khi khởi tạo.

## Cần lưu ý

1. **Ba loại timeout khác nhau.** `connect_timeout_seconds` chỉ giới hạn việc mở connection mới.
   Chờ mượn từ pool đã đầy là `pool_timeout` (mặc định 30s, chưa cấu hình). Timeout cho câu query
   chưa đặt: query treo sẽ treo mãi, cần quyết khi có service thật.
2. **Ngân sách connection.** Mỗi process tối đa `pool_size + max_overflow` = 7. Tăng số process
   hoặc pool thì tính lại so với `max_connections` (ADR-004, Task 5).
3. **Một engine cho mỗi process.** Tạo engine theo request là tạo pool mới mỗi lần.
4. **Engine nối lười.** Sai mật khẩu hay sai host chỉ lộ ra ở query đầu tiên, không phải lúc khởi động.
5. **Mật khẩu.** Chỉ gọi `get_secret_value()` khi dựng URL; không log `render_as_string(hide_password=False)`.
6. **Không ghép chuỗi URL.** `URL.create` tự escape `@`, `/`, `:`.
7. **Test dựa vào thuộc tính private** `_max_overflow`, `_pre_ping` của SQLAlchemy. Nâng version mà
   hai test này đỏ thì kiểm tra lại tên thuộc tính trước khi nghi code.

## So với HikariCP

| HikariCP | SQLAlchemy | Khác ở đâu |
|---|---|---|
| `maximumPoolSize` | `pool_size` + `max_overflow` | overflow được đóng ngay khi trả lại pool |
| `minimumIdle` | gần với `pool_size` | SQLAlchemy không mở sẵn |
| validation khi mượn | `pool_pre_ping` | ping mỗi lần lấy connection ra |
| `connectionTimeout` | `pool_timeout` | chờ mượn từ pool, không phải connect |
| `connectTimeout` của pgjdbc | `connect_args={"timeout": ...}` | asyncpg mặc định 60s |
