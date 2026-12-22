# Task 3: risk gate, sizing, kiểm lại trước khi đặt

## Dùng
- `evaluate_risk(signal, context, rules, limits) -> OrderPlan | Rejected`; `OrderPlan` đã có SL/TP trên lưới tick, `qty` trên
  lưới `qty_step`, `risk_amount = qty × |entry − SL đã làm tròn|`. Gửi lên sàn đúng các giá trị trong `OrderPlan`, đừng
  lấy lại SL/TP từ `Signal` (chưa làm tròn).
- `recheck_before_order(signal, last_price, max_drift) -> Rejected | None`: chỉ để quyết định huỷ (`STALE_PRICE`,
  `STOP_ALREADY_HIT`), đo `last_price` so với tín hiệu gốc.
- **Task 7 (`recheck_and_size`), lần risk gate thứ 2:** recheck qua rồi thì gọi
  `evaluate_risk(replace(signal, entry=last_price), context_mới, rules, limits)`. Size, kiểm phía SL/TP và
  `risk_amount` phải tính theo **giá mới** (lệnh market khớp gần `last_price`), không theo `signal.entry`.
- `RiskLimits` định nghĩa ở `domain/sizing.py`, xuất lại ở `domain/risk.py` (`__all__`); import từ `risk` như plan.
  Bootstrap (Task 6/8) dựng nó từ `TradingSettings`; chưa có hàm dựng sẵn (YAGNI).
- Builders cho test: `signal()`, `instrument()`, `limits()`, `risk_context()` trong `tests/support/builders.py`.

## Lưu ý
- `RiskContext.open_symbols` = cặp có vị thế trên sàn; `trades_today` đếm `placing/open/closed/unknown` (Task 6 phải đếm
  đúng như vậy, không tính lệnh đang chờ duyệt).
- Lỗ ngày: chạm đúng giới hạn là bị chặn (`>=`). `equity` phải là equity gồm unrealized PnL.
- `position_size` ném `SizeBelowMinimum` khi qty ≤ 0 hoặc < min (kể cả `min_qty = 0`), `evaluate_risk` đổi thành
  `Rejected`. Điều kiện trước: `entry > 0`, `entry != stop_loss` (gate kiểm, `position_size` không kiểm lại).
- `INVALID_STOP` gồm: entry ≤ 0, SL sai phía hoặc trùng entry, SL làm tròn ≤ 0, TP (đã làm tròn) không ở phía lời;
  `detail` bắt đầu bằng `entry`/`stop`/`target` để biết trường nào sai.
- `int(rules.max_leverage)` cắt phần lẻ; sàn trả `0`/`<1` thì qty theo ký quỹ = 0 → `SIZE_BELOW_MINIMUM`.
- Settings: phân số (0, 1], đòn bẩy 1..10 (trần cứng), TTL duyệt 30..86400 như `core`.

## Giới hạn còn lại
- Sizing chưa trừ phí và trượt giá: lỗ thật khi chạm SL = rủi ro + phí taker hai chiều + trượt giá (SL là lệnh market).
