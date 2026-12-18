# Task 9: backoff theo IP · Những điều cần lưu ý

Code: `domain/backoff.py`, `adapters/db/login_attempts.py`, `application/login.py`, migration `0003`
Kiểm tra: `make check`, `make smoke`

## Cần lưu ý
1. **Request bị chặn không được tính vào bộ đếm**, nên "5 request đồng thời thì đếm 5" chỉ đúng ở tầng repository. Qua HTTP, request bắt đầu sau lần thất bại thứ 3 bị trả 429. Test đồng thời nhắm thẳng `SqlLoginAttempts.record_failure`.
2. **Docker Desktop (WATCH trong plan):** request từ host tới gateway có thể mang cùng một IP (IP gateway của Docker), nên ở dev mọi client dùng chung một bộ đếm. Smoke test của Task 7 và 9 tự đăng nhập đúng sau khi hết block để xoá trạng thái.
3. **Lần đăng nhập thành công đầu tiên của user cũng báo `login_from_new_ip`** (lịch sử rỗng thì IP nào cũng "mới"), theo đúng chữ của plan. Ồn một lần; nếu phiền, bỏ qua khi lịch sử rỗng.
4. **IP không parse được** dùng chung một khoá `0.0.0.0` thay vì làm hỏng đăng nhập.
5. **Test refresh phải lọc `login_from_new_ip`** khỏi `notifier.events` vì mỗi lần login đều thêm sự kiện này.
6. `block_duration` giới hạn số mũ trước khi shift để `n` rất lớn không tạo số khổng lồ.

## Lệch so với plan
- Port `LoginAttempts.record_failure(ip, *, now) -> AttemptState` (không nhận `blocked_until`): adapter tính trạng thái mới bằng hàm thuần `next_state` ngay trong transaction đã khoá dòng.
- `AuditLog` thêm `recent_successful_ips`.
