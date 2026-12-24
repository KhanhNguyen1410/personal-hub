# P4b / Task 2: tài khoản giả và `PaperExchange`

- `domain/paper.py` thuần: giá khớp, phí, ký quỹ, điều kiện từ chối. `application/paper.py` ghép giá với kho.
  `adapters/db/paper.py` giữ transaction.
- **Thứ tự khoá:** mọi lần ghi khoá dòng `paper_account` trước. Lấy giá (mạng) luôn xong **trước** khi mở transaction.
- `cash` chỉ đổi trong `close`, cùng transaction với `UPDATE ... WHERE closed_at IS NULL`. Người đến sau cập nhật 0 dòng và
  nhận `NO_POSITION_CODE`.
- Tiền và vị thế đọc bằng một câu lệnh, nếu không một lần đóng chen giữa sẽ cho equity sai.
- Lỗi DB trước commit là `ExchangeUnavailable` (chưa ghi gì); lỗi trong lúc commit là `OrderOutcomeUnknown` (tra lại).
- Giờ vào lệnh lấy **trước** khi hỏi giá, nếu không nến kế tiếp có thể bị coi là "phút vào lệnh".
- Đòn bẩy mặc định 1x khi chưa ai gọi `set_leverage` (ký quỹ nhiều nhất).
- Vị thế đóng do SL/TP không có dòng trong `paper_orders`: không có `client_order_id` nào của ta cho nó, giống sàn thật.
- `starting_equity` chỉ dùng lúc tạo dòng `paper_account` đầu tiên; đổi env sau đó không đổi số dư.
