# Fixtures của trading

- `candles/BTC-USDT-SWAP_15m_2026-11.csv`: 2 880 nến 15m đã đóng (`confirm=1`) của BTC-USDT-SWAP, 2026-11-01 đến 2026-12-01 (UTC),
  tải ngày 2026-12-22 từ endpoint public `https://www.okx.com/api/v5/market/history-candles` (không key). Dòng `#` đầu file ghi nguồn.
  Cột `volume` là số contract (`vol`), không phải coin; chiến lược không dùng.
- `candles/BTC-USDT-SWAP_15m_2026-11.csv.instrument.json`: tick size, qty step, min qty (đơn vị coin = contract × `ctVal`), max leverage
  từ `/api/v5/public/instruments` cùng ngày.
- `golden/*.json`: kết quả backtest của hai chiến lược trên file trên. Sinh bằng `make backtest-golden`; không sửa tay.
