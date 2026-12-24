# Task 1: 2FA khi đăng nhập

## Cách dùng
- Bật, đổi, mất máy: `docs/runbooks/mfa.md`.
- Máy dev và CI tắt bắt buộc bằng `HUB_CORE_MFA_REQUIRED=false` trong `.env`. **`.env` cũ chưa có dòng này thì `core` không khởi động**: thêm dòng đó, hoặc chạy `make setup` để có khoá rồi đăng ký 2FA.

## Lưu ý
- Thứ tự trong `Login`: giữ chỗ backoff → mật khẩu → mã. Bộ đếm theo IP chỉ được xoá khi **đủ cả hai**; trả `mfa-required` không xoá.
- `SecondFactor.use` tiêu mã. Chỉ gọi sau khi mật khẩu đúng.
- Khoá sai hoặc mất là `MfaUnavailable` (503), không bao giờ là "user chưa có 2FA".
- Đổi mật khẩu bằng `create-user` không đụng tới 2FA.
- Sai mật khẩu hoặc mã ở trang Bảo mật là **403**, không phải 401: `apiFetch` coi 401 là hết phiên, refresh rồi tự gửi lại, tức là đoán hai lần.
- Test tạo mã: chỉ dùng mã của nhịp hiện tại và nhịp kế tiếp (`Authenticator.code(0)`, `code(1)`). Mã của nhịp trước có thể hết hạn giữa chừng, test sẽ lúc xanh lúc đỏ.
- e2e dùng user riêng `e2e-mfa`, để các test khác vẫn đăng nhập bằng một yếu tố.

## Sau khi `reviewer` xem
- Mọi hàm ghi `user_mfa` hoặc thay bộ mã phải gọi `_lock_user` đầu tiên. Bản đầu thiếu ở `start`: hai tab cùng đổi thiết bị có thể xoá thiết bị cũ mà vẫn báo thành công.
- `Proof` mang theo thiết bị đã chứng minh; `start` và `replace_recovery` kiểm lại nó dưới khoá.
- `/device/confirm` cũng qua `AttemptGate`: đoán trúng ở đó được trả 10 mã khôi phục.
- Mã khôi phục nằm ở state của `SecurityPage`; `holdPage()` chặn việc bị đẩy sang trang đăng nhập khi mã đang hiện.
- `enroll-mfa` luôn xoá thiết bị chờ khi thoát, kể cả Ctrl+C: khoá đã in ra terminal.
- Chưa làm: hỏi trước khi rời trang lúc mã khôi phục đang hiện; `actor` trong audit log lúc là username, lúc là UUID; giới hạn số thông báo `login_mfa_failed` (mỗi lần sai là một thông báo).
