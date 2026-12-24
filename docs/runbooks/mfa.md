# Runbook: xác thực hai lớp (2FA)

## Bật cho một user

1. `make enroll-mfa user=<tên>` (cần terminal thật vì lệnh hỏi mã). Máy dev cũ thiếu khoá thì chạy `make setup` rồi `make up` trước.
2. Quét mã QR bằng ứng dụng xác thực, gõ mã 6 số đang hiện. Sai ba lần thì lệnh dừng, 2FA vẫn tắt; xoá mục vừa thêm trong app rồi chạy lại.
3. Chép 10 mã khôi phục ra chỗ khác điện thoại. Chúng không hiện lại.

Mọi phiên cũ bị đăng xuất. Từ lúc này user luôn bị hỏi mã, kể cả khi `HUB_CORE_MFA_REQUIRED=false`.

## Đổi điện thoại, tạo lại mã khôi phục

Hub → **Bảo mật**. Cần mật khẩu và mã hiện tại (hoặc một mã khôi phục). Máy cũ vẫn dùng được cho tới khi máy mới xác nhận xong.

## Mất điện thoại

- Còn mã khôi phục: gõ nó vào ô mã khi đăng nhập, vào **Bảo mật** đổi thiết bị bằng một mã khôi phục khác.
- Hết mã: trên server chạy `make reset-mfa user=<tên>` rồi `make enroll-mfa user=<tên>`.

## Đăng nhập báo `mfa-unavailable` (503)

`core` không giải mã được secret trong DB: `HUB_CORE_MFA_KEY` thiếu hoặc không phải khoá lúc đăng ký. Đặt lại đúng khoá rồi khởi động lại `core`.
Mất hẳn khoá thì đặt khoá mới, chạy `reset-mfa` rồi `enroll-mfa` cho từng user (`reset-mfa` không cần khoá cũ).

## Nhận thông báo "Đúng mật khẩu nhưng sai mã 2FA"

Có người (hoặc chính bạn gõ nhầm) đã nhập đúng mật khẩu. Không phải bạn thì đổi mật khẩu ngay.

## Mã đúng mà vẫn bị từ chối

- Mỗi mã chỉ dùng một lần; mã vừa dùng để đăng ký hay đổi thiết bị cũng tính. Chờ mã mới.
- Đồng hồ điện thoại hoặc server lệch quá 30 giây.
- Sai nhiều lần thì IP bị chậm dần như khi sai mật khẩu.
