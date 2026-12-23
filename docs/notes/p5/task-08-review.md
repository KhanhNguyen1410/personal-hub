# Task 8: review bảo mật toàn nhánh

Hai lượt review trên `main...HEAD`: subagent `reviewer` (Opus) và `/code-review high`. Phát hiện không sửa nằm ở `rulings.md`.

## Đã sửa, mỗi mục có test đỏ trước

| Lỗi | Test |
|---|---|
| Lỗi đơn lẻ không bao giờ được báo (alert hết hạn trước lần gửi) | `test_alert_rules.py` |
| Log của service này mang tên service khác trong Loki (396/600 dòng ở test) | `test_log_pipeline.py` |
| Dòng log quá 16 KiB bị Docker cắt, không còn là JSON | `test_log.py` |
| Log thư viện đưa chữ tự do vào label và tin Telegram | `test_log.py` |
| Header không giải mã được làm request 500 và bắn cảnh báo | `test_tracing.py` |
| `traceparent` cờ `00` tắt được trace | `test_tracing.py` |
| `retMsg` 10004 chép API key vào log | `test_bybit_errors.py` |
| Credential có xuống dòng bị h11 in ra nguyên | `test_bybit_credentials.py` |
| `DETAIL:` của Postgres chép dòng dữ liệu vào log và span; `ALTER ROLE` lỗi ghi mật khẩu | `test_log.py`, `test_log_pipeline.py`, `test_observability_compose.py` |
| Body token sai dạng in một phần token | `test_service_token.py` |
| Grafana giữ `admin/admin` khi `.env` thiếu mật khẩu | `test_alert_secrets.py` |
| Link trong tin trống sau một giờ | `test_alert_rules.py` |
| `db-provision` tạo lại Postgres không có driver log | `test_observability_compose.py` |

## Điều cần nhớ

- Middleware bọc ngoài OTel phải giữ thuộc tính tên `.app`: FastAPI đi theo `.app` để tìm instrumentation, không thấy thì tự thêm span riêng.
- Credential Bybit giờ phải là một từ ASCII. Worker không khởi động nếu file secret có khoảng trắng bên trong.
- `log_error_verbosity=terse` đổi `command` của Postgres: lần `make up` tới container Postgres dev được tạo lại (dữ liệu giữ nguyên).
- `make up` với `observability` giờ dừng khi `HUB_GRAFANA_ADMIN_PASSWORD` rỗng.
- `event` của lỗi thư viện là `library_error:<logger>`.

## Chưa làm

- `make e2e`: đụng kill switch của DB dev.
