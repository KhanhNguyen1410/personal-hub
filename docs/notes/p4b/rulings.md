# Rulings P4b

Chỗ plan không khớp code thật hoặc để ngỏ, và cách đã chọn khi chạy một mạch không có Khánh.

| # | Task | Quyết định | Vì sao | Giá nếu sai |
|---|---|---|---|---|
| 1 | 0 | Spec lên **v1.11**, không phải v1.10 | P5 đã dùng v1.10 cho stack quan sát | Đổi một con số |
| 2 | 0 | Bỏ "testnet 7 ngày" ở đoạn "Phạm vi" của §4.1 | Cùng đoạn plan bảo sửa; để lại là tự mâu thuẫn | Thêm lại ba chữ |
| 3 | 1 | Nến 1 phút chỉ tính là đóng sau `CLOSE_GRACE` 2 giây, theo đồng hồ sớm hơn giữa máy và sàn | Sync chạy đúng giây 0; đọc nến chưa ghi xong rồi tăng `checked_until` là mất cú chạm | Phát hiện chậm thêm tối đa một nhịp sync, vẫn trong giới hạn ~2 phút |
| 4 | 1 | Cặp không tồn tại vẫn là `ExchangeRejected` | Thử lại không giúp gì; giữ như adapter cũ | Đổi một dòng |
| 5 | 2 | `reject_next_order` của contract harness thành `async` | Làm thiếu ký quỹ trên Postgres thật là một câu SQL | Không đổi ý nghĩa 13 test cũ |
| 6 | 2 | Đọc giá/vị thế trước khi đặt hoặc đóng được thử 3 lần | Giữ bài học final review S2 của P4: activity `NO_RETRY`, một lần chớp mạng không được biến trade thành `unknown` | Chậm thêm ~1 giây khi nguồn giá hỏng |
| 7 | 2 | Dùng lại id của lệnh khác → `ExchangeRejected(duplicate_order_id)` | Chưa ghi gì nên không phải "không rõ kết quả" | Id đã duy nhất theo thiết kế, thực tế không gặp |
| 8 | 3 | `close_position` chỉ thanh toán cặp đang đóng, không gọi `settle_due` cho cả tài khoản | Cặp kia mất giá không được chặn kill switch | Không có: cặp kia được thanh toán ở lần đọc kế tiếp |
| 9 | 3 | Không tăng hạn chờ `findBy*` của test FE dù một lần `make check` đỏ 5 test vì quá hạn 1 giây; chạy lại thì xanh | Test có sẵn từ trước, nới hạn là nới test; không thuộc phạm vi P4b | Thỉnh thoảng phải chạy lại `make web-check` khi máy bận |
| 10 | 4 | Xoá `make trading-smoke` và bài testnet ngay ở Task 4, không đợi Task 6 | Nó cần key và code đã xoá; để lại là một lệnh chắc chắn lỗi | Không có: `make paper-smoke` thay ở Task 6 |
| 11 | 4 | Bỏ `adapters/bybit/errors.py` (plan gợi ý giữ `check_body`) | Không còn ai dùng: `market_data.py` coi mọi lỗi là `ExchangeUnavailable` | Viết lại khi có adapter private (P8) |
| 12 | 4 | `obs-smoke.yaml` đặt `HUB_TRADING_MAX_TRADES_PER_DAY=100` | Hai bài smoke mở hơn 5 lệnh mỗi lượt | Chỉ ảnh hưởng stack smoke; giới hạn có unit test riêng |
| 13 | 5 | `amount()` cắt (không làm tròn) ở 8 chữ số lẻ | Ký quỹ chia cho đòn bẩy ra 24 chữ số; API vẫn trả đủ | Chỉ là cách hiện |
