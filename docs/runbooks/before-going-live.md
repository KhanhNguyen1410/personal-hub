# Checklist trước khi chạy thật

Dev một người chấp nhận vài đánh đổi (xem ADR-003). Trước khi đưa Hub ra ngoài máy dev, làm hết các mục này.

- [ ] **Khoá ký JWT mode 0600** (hiện 0644, `core/adapters/keys/keyring.py`): container chạy uid 10001 còn chủ
  file trên host là uid của bạn, nên dev phải để 0644. Chạy thật: chạy container với uid chủ file, hoặc dùng
  secret của orchestrator (P6), rồi đổi mode sang 0600 và thêm test cho mode đó.
- [ ] Bỏ `HUB_DEV_USERNAME` / `HUB_DEV_PASSWORD` khỏi env của `core` (P6).
- [ ] **Backup phải gồm volume `learning_files`, không chỉ `pg_dump`** (P6): dòng `documents` trong Postgres chỉ
  là bản ghi, byte của file nằm ở volume `learning_files` (`/data/documents`). Khôi phục chỉ một trong hai thì có
  dòng trỏ vào file không còn (tải về báo `stored-file-missing`) hoặc file mồ côi (ADR-008).
  Công cụ đã có từ P6 Task 7 (`restore.md`); còn phải chạy thật trên VPS.
