# ADR-018: Cảnh báo đi Alertmanager → Telegram bằng bot riêng

- Trạng thái: chấp nhận (2026-12-23, P5 Task 0)

## Bối cảnh

P3 đã có đường thông báo `core` → `telegram-bot` (ADR-011). Cảnh báo hạ tầng phải tới được cả khi chính hai service đó chết.

## Quyết định

- Loki ruler (lỗi trong log, có `request_id`) và Prometheus (service chết, sync đứng) cùng gửi tới Alertmanager.
- Alertmanager gọi thẳng Bot API bằng **bot thứ hai**, không qua `core` hay `telegram-bot`.
- Token và chat id là Docker secret như ADR-016, chỉ container `alertmanager` khai.
- Tin chứa tên lỗi, `request_id` và link Grafana; không chứa nội dung exception.

## Hệ quả

- ADR-011 giữ nguyên: mỗi bot token nằm ở đúng một nơi, `telegram-bot` vẫn là nơi duy nhất giữ token của bot duyệt.
- Hai cuộc chat trên Telegram: một để duyệt, một để nghe báo lỗi. Tắt tiếng bên này không ảnh hưởng bên kia.
- **Giới hạn:** cả máy (hoặc cả Docker) tắt thì không ai báo. Cần một "dead man's switch" ở ngoài máy, xét lại ở P8.
- Link là `127.0.0.1`, chỉ mở được trên máy chạy stack; P6 dùng SSH tunnel.

## Phương án đã loại

- **Webhook Alertmanager → `core` → `telegram-bot`:** đường báo lỗi phụ thuộc đúng thứ có thể đang hỏng.
- **Dùng chung bot token:** hai nơi giữ một token, trái ADR-011; xoay token phải sửa hai chỗ.
- **Email:** thêm SMTP và một bí mật nữa, chậm hơn, Khánh không theo dõi.
