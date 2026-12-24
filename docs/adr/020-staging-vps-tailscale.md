# ADR-020: Staging trên một VPS 8 GB, quản trị chỉ qua Tailscale

- Trạng thái: chấp nhận (2026-12-23, P6 Task 0, Khánh chốt)

## Bối cảnh

Spec §15 dòng 2 hoãn chọn VPS tới trước P6, dựa trên RAM đo thật. Số đo (P4, P5): ứng dụng cùng Temporal khoảng 1,0 GB cho 12
container; cụm quan sát 0,75–0,9 GB, trần 1,5 GB. Hub phải mở được từ điện thoại ở bất cứ đâu, còn SSH, Grafana và Temporal UI
thì không ai ngoài Khánh cần thấy.

## Quyết định

- **Hostinger KVM 2 (8 GB)**, Ubuntu LTS bản trơn, thuê ở Task 9. Staging ở `staging.ndk-studio.tech`.
- Hub mở công khai sau HTTPS và **2FA bắt buộc**. Từ internet chỉ thấy cổng 80 và 443.
- **SSH, Grafana, Temporal UI chỉ vào qua Tailscale.** SSH công khai chỉ đóng sau khi đã đăng nhập thử thành công qua Tailscale.
- `telegram-bot` và cụm giám sát không chạy ở staging. Staging chỉ gửi tin qua bot cảnh báo (chỉ gửi, không nhận).
- **Chỉ mở IPv4.** Docker có thể che IP thật của khách IPv6; khi đó backoff theo IP gộp mọi người vào một địa chỉ và chặn nhầm.
- Inventory dùng tên máy Tailscale; không ghi IP vào repo.

## Hệ quả

- 8 GB đủ cho staging bây giờ và prod ở P8 (staging khoảng 2,3 GB, prod khoảng 4 GB theo §8); đo lại sau 24 giờ chạy thật.
- Thay "SSH giới hạn IP" của spec cũ: IP nhà thay đổi, giới hạn theo IP sẽ có ngày tự khoá mình ở ngoài.
- Tailscale hỏng thì không SSH được; đường dự phòng là console trên web của Hostinger.
- VPS là một điểm hỏng duy nhất. Mất VPS thì còn bản backup trên máy Khánh, chậm nhất một ngày.

## Phương án đã loại

- **VPS 4 GB:** chỉ đủ một môi trường, tới P8 phải chuyển máy.
- **Đặt cả Hub sau Tailscale:** an toàn hơn nhưng điện thoại phải luôn bật VPN, và không học được phần mở ra internet.
- **WireGuard tự dựng:** thêm việc phân phối khoá và mở một cổng UDP, cùng kết quả.
