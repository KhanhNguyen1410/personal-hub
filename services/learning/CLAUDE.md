# learning

## Việc của service
Học tập: task kanban, note markdown, tài liệu upload (P2). Tự verify JWT của `core` bằng `JWKSClient`; schema và
role Postgres riêng (`learning`, `learning_svc`). Không gọi `core` khi xử lý request, trừ tải JWKS.

## Bản đồ file
- `domain/errors.py`: cây `LearningError`. Task 3–5 thêm `text.py`, `ordering.py`, `tasks.py`...
- `adapters/http/`: `health.py`, `manifest.py` (menu Hub), `problems.py` (bảng exception → problem+json), `ping.py` (tạm).
- `bootstrap.py` ráp object cụ thể (`create_app(settings, database, auth, keys)`); `settings.py` đọc `HUB_LEARNING_*`.
- `migrations/versions/`: Alembic, version table nằm ở schema `learning`.
- Test: `tests/unit`, `tests/integration` (Postgres thật), `tests/smoke` (qua gateway); helper ở `tests/support/learning_api.py`.

## Lệnh riêng
- `make test s=learning`: unit và integration (cần Docker).
- `make up profile="web learning"`: chạy cùng stack; `make smoke` kiểm qua gateway.
- Sau khi thêm service mới vào `deploy/registry.yaml`, restart `core` (registry chỉ đọc lúc khởi động).

## Bất biến không được phá
- `learning` không import `core` và ngược lại (import-linter `services-are-independent`); compose không `depends_on: core`.
- Scope: `learning:read` cho GET, `learning:write` cho POST, PUT, DELETE.
- Chưa từng có khoá JWKS thì 503 `auth-keys-unavailable`, không phải 401.
- Mọi lỗi qua `PROBLEMS`, dạng `urn:hub:problem:<slug>`; list có `limit` và `cursor` (§12.1).

## Chỗ dễ sai
- Khung được copy từ `core` có chủ ý (lần 2); đừng trừu tượng hoá vào `hub_common` trước P4.
- Dockerfile phải chép `pyproject.toml` của mọi thành viên workspace, nếu không `uv sync --locked` hỏng.
- `learning` lên trước `core`: 503 trong lúc chờ, tự hết sau ≤ 1 s kể từ khi `core` sẵn sàng.
