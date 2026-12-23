# Task 4b: chuyển Task 1 và 4 sang OKX

## Dùng
- `make trading-candles symbol=BTC-USDT-SWAP start=2026-11-01 end=2026-12-01 out=<file.csv>` (endpoint public `www.okx.com`, không key, không header demo).
- Settings: `HUB_TRADING_OKX_ENVIRONMENT` chỉ nhận `demo`; `okx_base_url`, `history_base_url`; `taker_fee` mặc định `0.0005`.

## Lưu ý
- Instrument JSON ở đơn vị coin (`lotSz × ctVal`). ETH có `ctVal=0.1`, nên khi tải ETH hãy kiểm lại `qty_step`.
- Cột `volume` trong CSV là số contract.
- `history-candles` giới hạn tốc độ (20 request / 2 giây); một tháng 15m chỉ ~10 trang nên chưa cần sleep. Tải nhiều tháng thì thêm.
- Golden test dùng `taker_fee=0.0005` cố định trong test, không đọc settings.
- Ngoài phạm vi: `okx_base_url` chưa được code nào dùng (Task 5); `trading.adapters.okx` mới chỉ có `history.py`.

## Giới hạn
- Phí 0.05% chưa xác nhận từ trang chính thức (trang `/fees` không liệt kê số); xem Ruling trong báo cáo.
