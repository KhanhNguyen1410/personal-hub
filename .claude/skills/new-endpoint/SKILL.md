---
name: new-endpoint
description: Thêm một endpoint (tài nguyên CRUD) vào service hiện có theo thứ tự test → domain → port → adapter → router → problem → fixture → migration. Chỉ chạy khi người dùng gõ /new-endpoint <service> <tài nguyên>.
disable-model-invocation: true
---

# Thêm endpoint vào service

Mẫu: lát cắt `notes` của `learning` (đơn giản nhất); `tasks` cho thứ tự/optimistic lock, `documents` cho upload.
Theo TDD: mỗi bước có test đỏ trước. Đường dẫn dưới đây tính từ `services/<svc>/`.

1. **Test (đỏ):** `tests/unit/test_notes.py` (use case với fake ở `tests/support/learning_fakes.py`), `tests/integration/test_notes_api.py` (Postgres thật).
2. **Domain:** `src/learning/domain/notes.py` (frozen dataclass; tiền dùng `Decimal`, thời gian dùng UTC), lỗi mới vào `domain/errors.py`.
3. **Port:** `application/ports.py` thêm `Protocol` (`NoteRepository`), ghi rõ lỗi nào được ném và thao tác nào atomic.
4. **Use case:** `application/notes.py` (`CreateNote`, `UpdateNote`: làm sạch bằng `domain/text.py` rồi gọi port). Danh sách dùng `application/paging.py` (keyset, không offset).
5. **Migration:** `migrations/versions/000N_<tên>.py` (`down_revision` đúng; có `downgrade`); cập nhật `tests/integration/test_migrations.py` (lên/xuống từng revision và cả chuỗi). Migration kiểu expand, không phá dữ liệu cũ.
6. **Adapter DB:** `adapters/db/{tables,notes}.py`; thao tác cạnh tranh là một câu SQL atomic (xem `tasks.py`, `UPDATE ... WHERE version = :expected`).
7. **Router:** `adapters/http/notes.py` mỏng; mỗi endpoint khai `require_scope`; phân trang `limit`/`cursor` qua `adapters/http/paging.py`. Nối vào `bootstrap.py` (chỉ đây tạo object cụ thể).
8. **Problem:** thêm dòng vào `adapters/http/problems.py` cho mỗi exception mới (RFC 9457, `slug` ổn định, `detail` không lộ dữ liệu nhạy cảm).
9. **Fixture:** thêm bảng mới vào câu `TRUNCATE` ở `tests/integration/conftest.py`.
10. **Kiểm tra:** `make test s=<svc>`, `make check`; ghi `docs/notes/pX/task-NN-*.md`.
