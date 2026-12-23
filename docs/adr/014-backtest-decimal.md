# ADR-014: Chỉ báo và backtest tự viết bằng `Decimal`, chạy chính code của lúc chạy thật

- Trạng thái: chấp nhận (2026-12-22, P4 Task 2–4; quyết định #1 và #10 của plan-p4, Khánh chốt)

## Bối cảnh

Spec cấm `float` cho tiền và giá. Thư viện phổ biến (`pandas` 3.1, `polars` 2.2, các thư viện backtest) tính bằng `float64`
và thêm dependency lớn; plan P4 cấm thêm dependency. Backtest viết riêng (vector hoá) cũng dễ lệch với logic chạy thật:
chiến lược, risk gate và cách làm tròn có thể khác nhau mà không ai thấy.

## Quyết định

- Chỉ báo (EMA, RSI Wilder, ATR) là hàm thuần trên `list[Decimal]` trong `domain/indicators.py`; chiến lược là hàm thuần của
  danh sách nến đã đóng (`domain/strategies.py`).
- Backtest (`domain/backtest.py`) là vòng lặp event-driven, gọi **đúng** `Strategy.evaluate` và `evaluate_risk` của chạy thật.
  Chỉ phần đặt lệnh được mô phỏng: vào ở open nến kế tiếp ± trượt giá (entry được neo lại như risk gate lần 2), SL/TP xét bằng
  high/low, cùng nến chạm cả hai thì tính SL, phí taker hai chiều, giới hạn ngày theo ngày VN.
- Golden test: nến thật đã chốt (`tests/fixtures/candles`) + kết quả đã chốt (`tests/fixtures/golden`). Đổi quy tắc là đổi
  golden có chủ ý (`make backtest-golden`), không sửa tay.
- Một test quét AST của `domain/` để chặn `float`.

## Hệ quả

- Chậm hơn vector hoá nhiều lần; với 15m × vài tháng × 2 chiến lược vẫn là giây, đủ cho P4.
- Backtest **lạc quan** ở ba chỗ (ghi lại, là điều kiện tiên quyết của P8 trước khi tin số liệu): không mô phỏng gap vượt SL
  (thoát đúng ở SL), trượt giá cố định, không có funding và chi phí chân TP trong ngân sách rủi ro. Không mô phỏng duyệt và kiểm
  lại giá.
- Mọi phép chia ảnh hưởng tới rủi ro đặt rounding rõ ràng trong `localcontext()`; không dựa vào context mặc định.
