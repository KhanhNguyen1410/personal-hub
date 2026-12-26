# Giao diện mới · Ghi chú học tập

> Viết dần theo từng bước của `docs/plan-ui.md`.

## Bước 1: khung trang

- **Biến CSS (custom property)** sống trong DOM lúc chạy, khác biến Sass bị thay lúc build. Vì vậy SVG dùng được `fill="var(--saffron)"`, còn canvas thì không.
- **`rem`/`px`/`dvh`.** `100dvh` là chiều cao thật của màn hình điện thoại khi thanh địa chỉ co giãn; `100vh` thì dài hơn và che mất chân trang.
- **Component có `children`** (`LearningPage`) thay cho kế thừa. JAVA≈: template method, nhưng phần thay đổi được truyền vào chứ không override.
- **`aria-current="page"`** vừa cho trình đọc màn hình biết trang đang mở, vừa là móc cho CSS. Một nguồn, không cần thêm class `active`.
- **Ảnh chụp không phải test.** Ảnh để người xem so với design; test giữ hành vi (đăng xuất được, không cuộn ngang, phông tải được).
