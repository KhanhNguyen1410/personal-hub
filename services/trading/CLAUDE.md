# trading

## Việc của service
Giao dịch **giả lập** (P4, P4b, ADR-019): chiến lược, risk gate, vị thế giả có SL/TP trên giá công khai của Bybit, nhật ký, kill switch.
Không có key sàn, không có đường gửi lệnh thật. Luật mô phỏng: `docs/adr/019-paper-trading.md`.
Tự verify JWT của `core` bằng `JWKSClient`; schema và role Postgres riêng (`trading`, `trading_svc`).
Có: `/manifest`, health, nhật ký lệnh + risk state + snapshot (Postgres), `/v1/trades`, `/v1/account`, `/v1/candles`, `/v1/kill-switch`. `TradeWorkflow` + activity (Task 7); `ScanWorkflow`, `SyncWorkflow`, `KillSwitchWorkflow`, `NotifyWorkflow` (child gửi thông báo) + worker (Task 8).

## Bản đồ file
- `domain/`: `market.py`, `indicators.py`, `strategies.py`, `risk.py` (risk gate, kiểm lại), `sizing.py` (size, làm tròn), `errors.py` (cây `TradingError`).
- `application/ports.py`: `MarketDataReader`, `CandleReader`, `OrderPlacer`, `PositionReader`, `Exchange`, `PaperStore`. `adapters/bybit/` (chỉ `GET /v5/market/*`): `market_data.py` (`PublicMarketData`), `parsing.py`, `history.py` (tải nến cho backtest).
- `domain/paper.py` (luật khớp, phí, `find_exit`, thuần), `application/paper.py` (`PaperExchange` = port `Exchange`), `adapters/db/paper.py` (`SqlPaperStore`: `paper_account`, `paper_positions`, `paper_orders`, `paper_leverage`). `application/candles.py`: cache 3 giây cho biểu đồ.
- `settings.py`: `HUB_TRADING_*`, mọi mức % là `Decimal` phân số.
- `domain/journal.py`: `TradeStatus` + `can_transition` (quyết định #12), record đọc ra, `plain()` (Decimal → chuỗi phẳng). `application/`: `kill_switch.py`, `queries.py`, `paging.py`.
- `adapters/db/`: `tables.py`, `trades.py`, `risk_state.py`, `snapshots.py` (SQLAlchemy Core). `adapters/http/`: `manifest.py`, `status.py`, `trades.py`, `account.py`, `candles.py`, `kill_switch.py`, `problems.py`.
- `domain/trade.py`: `clOrdId` (quyết định #14), tiêu đề duyệt (#13), `order_landed`. `application/trade.py`: use case của từng activity (`TradeUseCases`).
- `adapters/temporal/`: `workflows.py` (`TradeWorkflow`), `ops_workflows.py` (scan, sync, kill switch), `activities.py` + `ops_activities.py` (DTO chuỗi), `schedules.py` (`trading.scan` 15 phút, `trading.sync` 60 s), `starter.py` (`TemporalKillSwitchStarter`, nối lười), `cli.py` (`force-signal`, `scan-now`, `inspect`, `resolve-trade`). `worker.py`: `python -m trading.worker`. `application/`: `scan.py`, `sync.py`, `closing.py` (bằng chứng đã đóng), `resolve.py` (gỡ `unknown` bằng tay), `kill_switch.py` (API + phần worker).
- `bootstrap.py`: `create_app(settings, database, auth, keys)`, `trade_activities(exchange=, engine=, settings=)`.
- Test: `tests/workflow` (time-skipping; fake ở `support/trade_fakes.py`; đầu-cuối Postgres + `FakeExchange`), `tests/contract` (Fake và Paper chung một hợp đồng), `tests/unit`, `tests/integration` (Postgres thật), `tests/smoke` (qua gateway); helper `tests/support/trading_api.py`.

## Lệnh riêng
- Runbook: `docs/runbooks/trading-paper.md`.
- `make trading-resolve id=<trade id> reason="..."`: đóng một lệnh `unknown` mà tài khoản giả không còn giữ gì (runbook).
- `make test s=trading`; `make up profile="web trading"` rồi `make smoke`.
- `make obs-up`, `make obs-smoke`: worker thật với giá giả (`support/bybit_server.py`), project Compose riêng. Replay: `tests/workflow/test_replay.py`, history ghi bằng `tests/support/record_histories.py`; history cũ không sửa.
- Sau khi sửa `deploy/registry.yaml`, restart `core` (registry chỉ đọc lúc khởi động).

## Bất biến không được phá
- Một lệnh sống mỗi cặp do unique index một phần `uq_trades_live_symbol` bảo đảm; đổi tập trạng thái sống phải đổi cả index (migration) lẫn `LIVE_STATUSES`.
- Release kill switch chỉ khi snapshot sau halt sạch và journal không có lệnh `placing/open/unknown`, trong một giao dịch khoá `halt_state` (Khánh chốt 22/12/2026).
- Kill switch ghi `halted` TRƯỚC rồi mới khởi động workflow; khởi động lỗi là 503, `halted` vẫn giữ.
- Tiền ra JSON là chuỗi qua `plain()` (asyncpg trả `Decimal('1E+4')`).
- Chỉ gọi `GET /v5/market/*`, không key (`tests/unit/test_no_exchange_key.py`). Trade tiền thật (P8) phải có quyết định mới.
- Không có giá thì không đóng, không mở, không đoán: `ExchangeUnavailable`. `checked_until` chỉ tăng khi đã xét đủ nến.
- Gọi mạng lấy giá TRƯỚC khi mở transaction của `SqlPaperStore` (nó khoá dòng `paper_account`).
- Tiền, giá, khối lượng là `Decimal`; không `float`.
- Làm tròn theo hướng ít rủi ro: qty xuống, SL ra xa entry, TP về phía entry; size tính từ SL đã làm tròn.
- `trading` không import `core`/`learning` và ngược lại; compose không `depends_on: core`.
- Scope: `trading:read` cho GET, `trading:execute` cho thao tác lệnh, `trading:kill` cho kill switch.
- Lỗi đặt lệnh không rõ kết quả là `OrderOutcomeUnknown`: tra theo `clOrdId`, không gửi lại. `place_entry`/`emergency_close` luôn `NO_RETRY`; `placing` ghi TRƯỚC khi gửi.
- Chỉ TradeWorkflow ghi lệnh `placing` còn trẻ; sync và kill switch chỉ ghi lệnh cũ hơn `PLACING_ORPHAN_AFTER` (15 phút), bằng `transition` có kiểm tra. Ngưỡng lớn hơn tổng timeout của `placing` (có test).
- `clOrdId` đóng của kill switch có run id của workflow (`kill_close_client_order_id`); không bao giờ dùng lại id giữa hai run. Kill switch chỉ huỷ và đóng, không có activity đặt lệnh vào.
- Sync lưu snapshot MỖI lần chạy, dấu giờ lấy trước khi đọc sàn; halted + còn vị thế thì khởi động vòng kill mới (nếu không có vòng nào đang chạy) và báo critical.
- Risk gate lần 2 không bao giờ tăng qty: gửi min(qty mới, `approved_qty`). Lệnh đóng "chết, filled 0" là vị thế CÒN (critical), chỉ `no_position` là hết.
- Mọi trạng thái sống có đường thoát: `awaiting_approval` quá `approval_orphan_after` bị sync chuyển `cancelled_stale`. Patch id `kill-close-skip-reconcile-when-not-sent` không được đổi tên.
- `cancel_all` KHÔNG huỷ SL/TP/trailing stop của vị thế (`POSITION_STOPS`); chỉ lệnh vào và lệnh điều kiện. Vị thế kill switch chưa đóng được phải còn SL.
- `closed` là trạng thái cuối: chỉ ghi khi closed-pnl phủ đủ qty của lệnh (hoặc qty đã khớp của lệnh vào đã xong), `closing.py`.
- `unknown` chỉ rời đi theo bằng chứng của sàn (có SL → `open`; hết vị thế + đủ closed-pnl → `closed`), và chỉ khi `find_order` cho thấy lệnh vào CỦA TA đã khớp (giao dịch tay cùng cặp không phải bằng chứng), hoặc `resolve-trade`; `resolve-trade` từ chối khi sàn còn vị thế hay lệnh vào chưa xong, và khi lệnh đã khớp mà closed-pnl chưa đủ (trừ `--without-pnl`, ghi vào event).
- Equity đầu ngày do lần sync đầu sau 0 giờ VN ghi, không ghi đè trong ngày; risk gate chỉ là dự phòng.
- Sync và kill switch không chờ core: thông báo đi qua child `NotifyWorkflow` (ABANDON). Patch id không được đổi tên: `ops-notify-in-child`, `trade-alert-when-journal-fails`, `trade-recheck-invisible-entry`.
- Thêm setting vào `TradingSettings` thì thêm vào `x-trading-settings` (compose) và `.env.example`; `market_base_url` cố ý không truyền vào container.
