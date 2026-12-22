# Task 4: backtest, dữ liệu lịch sử, golden test

## Dùng
- `make trading-candles symbol=BTCUSDT start=2026-11-01 end=2026-12-01 out=<file.csv>` tải nến đã đóng từ endpoint public mainnet
  (không key) và ghi thêm `<file.csv>.instrument.json` (tick, qty step, min qty, max leverage).
- `make backtest strategy=rsi_trend file=<file.csv>` in báo cáo; đọc `<file>.instrument.json` bên cạnh. Giới hạn rủi ro, phí, trượt
  giá, vốn đầu lấy từ `TradingSettings` (`HUB_TRADING_*`), nên đổi env là đổi kết quả.
- `make backtest-golden` sinh lại hai file golden (thêm `--json-out`). Golden test dùng giá trị cố định, không đọc settings.

## Quy tắc mô phỏng (plan #10) và các chỗ tự chọn
- Vào ở open nến kế tiếp ± trượt giá; SL/TP xét từ **chính nến khớp** trở đi (vào ở open nên nến đó đã diễn ra sau khi vào).
- Cùng nến chạm SL và TP → SL. Giá thoát = đúng mức SL/TP (không mô phỏng gap vượt SL).
- Phí taker = notional × `taker_fee` ở lúc vào và lúc thoát; `BacktestTrade.pnl` là **đã trừ phí**, `fees` là tổng hai phí.
- Vốn trong backtest chỉ gồm lãi lỗ đã chốt (không có unrealized): lỗ ngày tính theo equity đã chốt đầu ngày VN.
- Chỉ đánh giá chiến lược khi không có vị thế; tín hiệu bị risk gate từ chối thì bỏ.
- `max_drawdown` = phân số so với đỉnh equity (đỉnh ban đầu là vốn đầu); tỷ lệ làm tròn 8 chữ số.

## Giới hạn
- Không mô phỏng duyệt, kiểm lại giá, funding, thanh lý, partial fill.
- `profit_factor` là `None` khi không có lệnh thua. Số liệu của hai chiến lược chỉ để ghi nhận, không phải tiêu chí.
- Nến tải về được ghi trong git (≈ 200 KB); muốn đổi kỳ dữ liệu phải tải lại và sinh lại golden.
