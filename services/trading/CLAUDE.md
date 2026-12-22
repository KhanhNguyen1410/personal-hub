# trading

## Việc của service
Giao dịch (P4): chiến lược, risk gate, đặt lệnh có stop-loss trên OKX **Demo Trading**, nhật ký và kill switch.
Tự verify JWT của `core` bằng `JWKSClient`; schema và role Postgres riêng (`trading`, `trading_svc`).
Task 1 mới có khung: `/manifest`, `/v1/status`, health, migration baseline. Phần còn lại theo `docs/plan-p4.md`.

## Bản đồ file
- `domain/`: `market.py`, `indicators.py`, `strategies.py`, `risk.py` (risk gate, kiểm lại), `sizing.py` (size, làm tròn), `errors.py` (cây `TradingError`).
- `application/ports.py`: `MarketDataReader`, `OrderPlacer`, `PositionReader`, `Exchange`. `adapters/okx/`: `client.py` (ký, gửi), `exchange.py` (3 port, đổi contract↔coin), `errors.py`, `parsing.py`, `signing.py`, `history.py`, `recorder.py`. `secrets.py`: `OkxCredentials` (file secret).
- `settings.py`: `HUB_TRADING_*`, mọi mức % là `Decimal` phân số.
- `adapters/http/`: `manifest.py` (menu Hub), `status.py` (route có auth, đích smoke tới Task 6), `problems.py`.
- `bootstrap.py`: `create_app(settings, database, auth, keys)`.
- Test: `tests/contract` (Fake và OKX chung một hợp đồng), `tests/unit`, `tests/integration` (Postgres thật), `tests/smoke` (qua gateway); helper `tests/support/trading_api.py`.

## Lệnh riêng
- `make test s=trading`; `make up profile="web trading"` rồi `make smoke`.
- Sau khi sửa `deploy/registry.yaml`, restart `core` (registry chỉ đọc lúc khởi động).

## Bất biến không được phá
- `okx_environment` chỉ nhận `demo` (live ở P8).
- Tiền, giá, khối lượng là `Decimal`; không `float`.
- Làm tròn theo hướng ít rủi ro: qty xuống, SL ra xa entry, TP về phía entry; size tính từ SL đã làm tròn.
- `trading` không import `core`/`learning` và ngược lại; compose không `depends_on: core`.
- Scope: `trading:read` cho GET, `trading:execute` cho thao tác lệnh, `trading:kill` cho kill switch.
- Lỗi đặt lệnh không rõ kết quả là `OrderOutcomeUnknown`: tra theo `clOrdId`, không gửi lại. Key OKX chỉ đến từ file `/run/secrets`, không bao giờ vào env, log, fixture.
