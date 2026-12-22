# learning

## Việc của service
Học tập: task kanban, note markdown, tài liệu upload (P2). Tự verify JWT của `core` bằng `JWKSClient`; schema và
role Postgres riêng (`learning`, `learning_svc`). Không gọi `core` khi xử lý request, trừ tải JWKS.
Worker Temporal (P3, `python -m learning.worker`, task queue `learning`): workflow "kế hoạch buổi sáng" 07:00 HCM,
gọi `core` (duyệt, thông báo) bằng service token `learning-worker`, không bao giờ bằng token người dùng.

## Bản đồ file
- `domain/`: `errors.py` (cây `LearningError`), `text.py` (quy tắc chữ, một chỗ), `ordering.py` (vị trí thẻ), `tasks.py`, `notes.py`, `documents.py`.
- `application/`: `ports.py`, `paging.py` (keyset), `tasks.py` (`CreateTask`, `UpdateTask`), `notes.py` (`CreateNote`, `UpdateNote`), `documents.py` (`UploadDocument`, `RenameDocument`, `DeleteDocument`).
- `adapters/db/`: `tables.py`, `tasks.py` (SQL, advisory lock, đánh số lại cột), `notes.py`, `documents.py`.
- `adapters/storage/local.py`: `LocalStorage` (file trên volume `learning_files`, xem ADR-008).
- `adapters/http/`: `health.py`, `manifest.py` (menu Hub), `problems.py` (bảng exception → problem+json).
- `domain/planning.py`, `application/morning_plan.py`; `adapters/temporal/`: `workflows.py`, `activities.py`, `schedule.py`, `cli.py`; `worker.py` (entry, ngoài các lớp).
- `bootstrap.py` ráp object cụ thể (`create_app(settings, database, auth, keys)`, `build_worker_dependencies` cho worker); `settings.py` đọc `HUB_LEARNING_*`.
- `migrations/versions/`: Alembic, version table nằm ở schema `learning`.
- Test: `tests/unit`, `tests/integration` (Postgres thật), `tests/workflow` (Temporal), `tests/smoke` (qua gateway); helper ở `tests/support/learning_api.py`.

## Lệnh riêng
- `make test s=learning`: unit và integration (cần Docker).
- `make up profile="web learning"`: chạy cùng stack; `make smoke` kiểm qua gateway.
- `make morning-plan [ttl=60]`, `make temporal-history wf=<id> out=<file>`; skill `/temporal-testing`.
- Sau khi thêm service mới vào `deploy/registry.yaml`, restart `core` (registry chỉ đọc lúc khởi động).

## Bất biến không được phá
- Mọi thay đổi thứ tự thẻ (thêm, kéo) chạy trong transaction giữ advisory lock `TASK_ORDER_LOCK`.
- Kéo thẻ **không** tăng `version`; sửa (PUT) thì có, lệch `version` là 409.
- `learning` không import `core` và ngược lại (import-linter `services-are-independent`); compose không `depends_on: core`.
- Danh sách note không bao giờ kéo `body`; BE lưu HTML nguyên văn, FE chịu trách nhiệm render an toàn.
- File upload: khoá lưu là `id.hex`, không bao giờ từ tên file; ghi `.part` rồi `os.replace`; upload ghi file trước rồi mới thêm dòng, xoá thì dòng trước rồi file (lỗi chỉ để file mồ côi).
- Tải về luôn `attachment`, tên thật chỉ ở `filename*` đã percent-encode; không tin `Content-Type` của client.
- Scope: `learning:read` cho GET, `learning:write` cho POST, PUT, DELETE.
- Chưa từng có khoá JWKS thì 503 `auth-keys-unavailable`, không phải 401.
- Mọi lỗi qua `PROBLEMS`, dạng `urn:hub:problem:<slug>`; list có `limit` và `cursor` (§12.1).
- `reschedule` chỉ đổi task **còn** quá hạn và chưa `done` (điều kiện trong câu UPDATE), có tăng `version`.
- Không sửa history trong `tests/workflow/histories/`; đổi workflow thì `workflow.patched` + history mới.

## Chỗ dễ sai
- `LocalStorage` xoá `.<hex>.part` còn sót lúc khởi động: chỉ an toàn khi một tiến trình `learning` dùng volume.
- Thư mục `files_dir` phải có và ghi được lúc khởi động, không thì `create_app` ném `StorageNotWritable`; test truyền `files_dir=tmp_path`.
- Backup phải gồm volume `learning_files`, không chỉ `pg_dump`.
- Health router và Dockerfile đã dùng chung (P3 Task 1: `hub_common.web.health`, `deploy/docker/service.Dockerfile`).
  Phần DB (`migrations/env.py`, fixture Postgres) vẫn copy có chủ ý; đừng rút vào `hub_common` trước P4.
- `learning` lên trước `core`: 503 trong lúc chờ, tự hết sau ≤ 1 s kể từ khi `core` sẵn sàng.
