# Task 3: `hub_common.web` và `hub_common.log` · Những điều cần lưu ý

Code: `libs/hub_common/src/hub_common/{web/,log.py}` · Test: `libs/hub_common/tests/unit/`
Kiểm tra: `make test s=hub_common`, `make check`

## Dùng thế nào (mọi service)
```python
configure_logging()                       # lúc khởi động
app.add_middleware(RequestIdMiddleware)
install_problem_handlers(app, {ThingNotFound: ProblemSpec(status=404, slug="thing-not-found", title="Thing not found")})
```

## Cần lưu ý
1. **Mapped exception đăng ký theo từng loại** (`app.add_exception_handler(cls, ...)`), không qua handler `Exception`. Nhờ vậy
   response đi qua `RequestIdMiddleware` và subclass vẫn khớp (Starlette tra theo MRO).
2. **Lỗi 500 chạy ngoài middleware:** handler tự lấy id từ `scope["hub.request_id"]`, tự gắn header và tự bind `request_id` vào log.
   Middleware bỏ qua việc thêm header nếu đã có (tránh header hai giá trị).
3. **Lỗi 500 vẫn bị Starlette ném lại sau khi gửi response** (uvicorn sẽ log traceback thêm một lần). Đó là hành vi của Starlette.
4. **`X-Request-Id` từ client chỉ nhận UUID chuẩn 36 ký tự;** còn lại bị thay bằng UUID mới (id đi vào log, nên không tin client).
5. **`configure_logging` ghi đè handler của root logger.** Test có fixture `reset_logging` (autouse) để dọn.
6. **mypy:** thêm `explicit_package_bases` và `mypy_path` vào `pyproject.toml`. Package `src/` mới phải thêm vào `mypy_path`.
7. Dependency mới: `fastapi`, `structlog` (`hub_common`), `httpx` (dev, test) — Khánh duyệt ngày 18/12/2026.
