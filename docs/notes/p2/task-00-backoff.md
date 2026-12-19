# P2 Task 0: backoff đăng nhập hết check-then-act

## Chọn gì và vì sao
- **Khoá dòng `login_attempts` trong một transaction ngắn, ghi trước một lần thất bại, rồi mới chạy argon2.**
  Đăng nhập đúng thì `clear`.
- Không giữ khoá qua argon2: mỗi request chờ chiếm một connection (pool 7), thành đường DoS.
- Không giới hạn đồng thời trong process: sai khi có nhiều process.
- `reserve` là một câu `INSERT ... ON CONFLICT (ip) DO UPDATE SET ip = login_attempts.ip RETURNING`:
  vừa tạo vừa khoá dòng. Cách `DO NOTHING` rồi `SELECT FOR UPDATE` có khe cho `clear` xoá dòng ở giữa → 500.

## Giới hạn
- Hai request **đúng** mật khẩu đến cùng lúc sau 2 lần sai: một cái nhận 429 (lần đặt chỗ thứ 3 đã
  đặt `blocked_until`). Chấp nhận: hiếm, người dùng thử lại sau 1 giây.
- Request bị chặn không đếm thêm; request được nhận thì đã đếm trước cả khi mật khẩu đúng, rồi `clear` xoá.

## Bằng chứng đỏ trước sửa
- HTTP: `assert Counter({401: 10}) == Counter({429: 7, 401: 3})`.
- Unit song song (`verify_calls == 3`): **chưa quan sát đỏ đúng lý do `verify_calls == 10`**. Tôi đổi `FakeAttempts`
  cùng lúc với test nên lần đỏ đầu là `AttributeError: ... no attribute 'get'`. Test HTTP trên hạ tầng thật đã
  chứng minh lỗi; unit chỉ xanh sau sửa.
