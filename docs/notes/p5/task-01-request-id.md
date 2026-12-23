# Task 1: log đủ dùng, `request_id` xuyên HTTP và Temporal

## Cách dùng
- Gọi service nội bộ: `internal_client(...)` thay cho `httpx.AsyncClient(...)`. **Không** dùng cho Bybit hay API bên ngoài.
- Việc không bắt đầu từ HTTP (update Telegram, script): bọc bằng `with request_context(str(uuid4()))`.
- Tìm mọi thứ của một lượt workflow theo Schedule: lọc log theo `workflow_run_id`, nó cũng là `request_id`.

## Lưu ý
- `configure_logging()` gọi hai lần: lần đầu trước khi đọc settings, để settings sai cũng ra một dòng JSON `process_crashed`.
- `TracingInterceptor` chỉ chuyển header qua workflow khi client có **span thật**, tức là process đã có `TracerProvider`. Ở test,
  `hub_common.testing.temporal` lo việc này; ở production là `configure_tracing` (Task 2), kể cả khi không export.
- Lỗi 500 được ghi một lần (`unhandled_error`, có `request_id`). Bản uvicorn ghi lại thì bị lọc, vì nó không có id và sẽ thành cảnh báo thứ hai.
- Policy thử vô hạn (`maximum_attempts=0`, như `RECONCILE`) chỉ ghi `warning`; workflow tự báo khi hết ngân sách thời gian.
- Trên time-skipping server `retry_policy` là `None`, nên mọi lần lỗi đều là `error`. Test phân biệt lần thử phải dùng `local_temporal_env`.
- `activity_retry_lint` bỏ qua `super().execute_activity(...)` (interceptor, không phải workflow).
