# Giao diện mới · Ghi chú học tập

> Viết dần theo từng bước của `docs/plan-ui.md`.

## Bước 1: khung trang

- **Biến CSS (custom property)** sống trong DOM lúc chạy, khác biến Sass bị thay lúc build. Vì vậy SVG dùng được `fill="var(--saffron)"`, còn canvas thì không.
- **`rem`/`px`/`dvh`.** `100dvh` là chiều cao thật của màn hình điện thoại khi thanh địa chỉ co giãn; `100vh` thì dài hơn và che mất chân trang.
- **Component có `children`** (`LearningPage`) thay cho kế thừa. JAVA≈: template method, nhưng phần thay đổi được truyền vào chứ không override.
- **`aria-current="page"`** vừa cho trình đọc màn hình biết trang đang mở, vừa là móc cho CSS. Một nguồn, không cần thêm class `active`.
- **Ảnh chụp không phải test.** Ảnh để người xem so với design; test giữ hành vi (đăng xuất được, không cuộn ngang, phông tải được).

## Bước 2: đăng nhập và Tổng quan

- **Cache theo `queryKey`.** Hai component gọi cùng một key thì chỉ có một request và một bản dữ liệu. Đánh dấu xong một việc, số ở ô Learning đổi theo mà hai bên không biết nhau. JAVA≈: `@Cacheable` cùng key, thêm việc tự báo cho người đang đọc.
- **Optimistic update** gồm bốn bước: huỷ lượt tải dở, sửa cache, gọi server, lỗi thì sửa ngược. Xong thì tải lại để khớp với server.
- **State tối thiểu.** Cái gì tính được từ dữ liệu có sẵn thì đừng lưu thêm. "Đã xong" suy từ cache nên không bao giờ lệch.
- **Giao diện đổi chỗ dưới con trỏ là lỗi**, nhất là với nút không rút lại được. Để người dùng tự bấm sang mục kế.
- **`aria-pressed`** cho nút bật/tắt: tên nút giữ nguyên, trạng thái đọc riêng.
