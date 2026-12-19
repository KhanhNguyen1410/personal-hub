# P2 Learning Implementation Plan

> Trạng thái: **mới có Task 0**. Phần còn lại chưa lập; lập plan đầy đủ (Opus) từ spec §9 P2 trước khi code.

## Task 0: Chuyển từ review P1

Việc đầu tiên của phase, trước mọi task Learning.

- [ ] **Bước 1: Backoff đăng nhập hết check-then-act.** Hiện `Login._refuse_if_blocked` rồi `record_failure`
  (`services/core/src/core/application/login.py`): N request song song qua cổng trước lần thất bại thứ 3,
  Traefik burst 10 nên mỗi chu kỳ thử được ~10 mật khẩu thay vì 1. Viết test đỏ trước (N request song song
  vào cùng IP, đếm số lần argon2 chạy / số request không bị 429), rồi sửa: khoá dòng `login_attempts`
  (`SELECT ... FOR UPDATE`) trước argon2, hoặc giới hạn đồng thời theo IP. Chọn một, ghi lý do vào notes.
