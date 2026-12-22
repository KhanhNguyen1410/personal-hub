# Task 2: chỉ báo và hai chiến lược

## Dùng
- `from trading.domain.strategies import STRATEGIES`; `STRATEGIES["rsi_trend"].evaluate(candles)` trả `Signal | None`. Nến cuối phải là nến **đã đóng**.
- Chỉ báo: `rsi(closes)`, `ema(values, period)`, `atr(candles)`; phần tử chưa đủ dữ liệu là `None`. RSI đầu tiên ở index 14, ATR đầu tiên ở index 14 (TR 1..14, kiểu TA-Lib), EMA đầu tiên ở index `period-1`.
- Test dùng `tests/support/builders.py`: `candle`, `candles_from_closes`, `candles_from_rows((high, low, close))`.

## Lưu ý
- RSI tham chiếu: chuỗi 15 giá cổ điển cho **70.46** (gain 3.34 / loss 1.40 trên 14 thay đổi, tính tay), không phải 70.53 hay được trích (số đó dùng giá gốc chưa làm tròn).
- `RsiTrend` cắt cửa sổ về 215 nến cuối; Task 4 (backtest) có thể đưa cả lịch sử, kết quả vẫn như nhau.
- `BreakoutRetest`: SL = đáy (đỉnh) nến retest đúng bằng, **chưa trừ 1 tick**; Task 3 làm tròn tick khi sizing. Nến retest có low == close (rủi ro 0) thì không phát tín hiệu.
- Phá vỡ liên tiếp: mỗi nến trong 5 nến trước nến hiện tại được thử làm nến phá vỡ với vùng R riêng; nến phá vỡ nào mà nến retest đầu tiên của nó là nến hiện tại thì phát tín hiệu (mua kiểm trước, rồi bán).

## Giới hạn còn lại
- Chưa kiểm dữ liệu đầu vào (nến liên tục, cùng symbol, đã sắp xếp); Task 4 (nạp dữ liệu) và scan (Task 8) lo.
