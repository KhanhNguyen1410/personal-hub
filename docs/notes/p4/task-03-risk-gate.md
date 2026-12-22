# Task 3: risk gate, sizing, kiểm lại trước khi đặt

## Dùng
- `evaluate_risk(signal, context, rules, limits) -> OrderPlan | Rejected`; `OrderPlan` đã có SL/TP trên lưới tick, `qty` trên
  lưới `qty_step`, `risk_amount = qty × |entry − SL đã làm tròn|`. Gửi lên sàn đúng các giá trị trong `OrderPlan`, đừng
  lấy lại SL/TP từ `Signal` (chưa làm tròn).
- `recheck_before_order(signal, last_price, max_drift) -> Rejected | None`: so với giá **của tín hiệu** (`signal.entry`,
  `signal.stop_loss`). Gọi trước lần risk gate thứ hai ở Task 7.
- `RiskLimits` định nghĩa ở `domain/sizing.py`, xuất lại ở `domain/risk.py` (`__all__`); import từ `risk` như plan.
  Bootstrap (Task 6/8) dựng nó từ `TradingSettings`; chưa có hàm dựng sẵn (YAGNI).
- Builders cho test: `signal()`, `instrument()`, `limits()`, `risk_context()` trong `tests/support/builders.py`.

## Lưu ý
- `RiskContext.open_symbols` = cặp có vị thế trên sàn; `trades_today` đếm `placing/open/closed/unknown` (Task 6 phải đếm
  đúng như vậy, không tính lệnh đang chờ duyệt).
- Lỗ ngày: chạm đúng giới hạn là bị chặn (`>=`). `equity` phải là equity gồm unrealized PnL.
- `position_size` ném `SizeBelowMinimum` (không trả qty nhỏ hơn min), `evaluate_risk` đổi thành `Rejected`.
- `int(rules.max_leverage)` cắt phần lẻ; sàn trả `0`/`<1` thì qty theo ký quỹ = 0 → `SIZE_BELOW_MINIMUM`.
- Settings: phân số (0, 1], đòn bẩy 1..10 (trần cứng), TTL duyệt 30..86400 như `core`.

## Giới hạn còn lại
- Chưa kiểm TP đúng phía hay TP trùng entry sau khi làm tròn về phía entry (chiến lược đặt TP = 2R nên thực tế không xảy
  ra); sàn sẽ từ chối nếu sai.
- Sizing chưa trừ phí và trượt giá: lỗ thật khi chạm SL = rủi ro + phí taker hai chiều + trượt giá (SL là lệnh market).
- Không kiểm SL làm tròn về 0 hoặc âm (giá rất nhỏ với tick lớn); với BTC/ETH không xảy ra.
