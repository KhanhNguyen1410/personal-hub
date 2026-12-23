# P4b / Task 1: nguồn giá công khai

- `PublicMarketData` chỉ có `GET /v5/market/*`. Mọi lỗi (mạng, 403, 429, 5xx, `retCode` ≠ 0, thân hỏng) là
  `ExchangeUnavailable`; chỉ "không có cặp này" là `ExchangeRejected`. Chuỗi lỗi có path, không có host hay query.
- `candles_since` đi từng cửa sổ đúng 1000 phút, vì Bybit trả các dòng **mới nhất** của cửa sổ. Thiếu một phút bất kỳ,
  kể cả phút mới nhất, là lỗi.
- "Đã đóng" xét theo giờ **sớm hơn** của máy và của sàn (`time` trong phản hồi), trừ thêm 2 giây (`CLOSE_GRACE`). Sync chạy
  đúng giây 0, nên không có khoảng chờ này thì có thể đọc nến thiếu những khớp lệnh cuối rồi đánh dấu đã xét.
- `is_closed` nhận độ dài nến. `history.py` vẫn chỉ tải 15m; golden backtest không đổi.
- `history_base_url` đổi tên thành `market_base_url` (`HUB_TRADING_MARKET_BASE_URL`).
