# Fixtures của trading

- `candles/BTCUSDT_15m_2026-11.csv`: 2 880 nến 15m đã đóng của BTCUSDT linear, 2026-11-01 đến 2026-12-01 (UTC), tải ngày
  2026-12-22 từ endpoint public mainnet `https://api.bybit.com/v5/market/kline` (không key). Dòng `#` đầu file ghi nguồn.
- `candles/BTCUSDT_15m_2026-11.csv.instrument.json`: tick size, qty step, min qty (coin), max leverage từ
  `/v5/market/instruments-info` cùng ngày.
- `golden/*.json`: kết quả backtest của hai chiến lược trên file trên. Sinh bằng `make backtest-golden`; không sửa tay.
- `bybit/*.json`: phản hồi **ghi thật** từ Bybit testnet bằng `make trading-record-fixtures` (`_source: recorded`; đã xoá
  `userId`/cursor). Hiện mới có dữ liệu thị trường (tickers, kline, instruments). Phản hồi private còn thiếu vì testnet từ
  chối key (10003); trong lúc đó `support/bybit_replay.py` dùng thân viết tay theo tài liệu v5.
