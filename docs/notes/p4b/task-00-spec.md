# P4b / Task 0: spec, ADR, thử nguồn giá

- `GET /v5/market/{tickers,kline,instruments-info}` trả `retCode` 0 từ máy này, không key. Không bị chặn vùng.
- `kline` trả **mới nhất trước**, và nến đầu tiên thường đang chạy; không có cờ "đã đóng".
- ADR-019 giữ luật mô phỏng; code và test phải theo bảng đó. Đổi luật thì sửa ADR trước.
- Spec chỉ sửa đúng bảng ở Task 0; các chỗ khác còn chữ Bybit (nhật ký thay đổi cũ, ví dụ thư mục) là cố ý.
