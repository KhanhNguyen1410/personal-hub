# P4 Trading Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: dùng `superpowers:executing-plans` để làm từng task (không dùng subagent-driven, vì spec §11.7b yêu cầu code ở phiên chính). Mỗi task một phiên. Các bước dùng checkbox (`- [ ]`).

> Trạng thái: lập 22/12/2026. 22/12/2026: spec v1.8 đổi sang OKX Demo (Task 4b, Task 5 làm theo OKX); spec v1.9 quay lại **Bybit testnet** — Task 8b thay adapter OKX; chỗ nào trong Task 4b–8 nói OKX thì hiểu theo bảng của Task 8b. Khánh đã chốt 4 câu hỏi chặn (thư viện, exchange client, chiến lược + risk gate, giữ API key) và cách A (Schedule 15 phút, mỗi workflow làm một việc). Các điểm còn lại ở bảng "Quyết định đã chốt" cuối file. **23/12/2026: đã merge (PR #14, `89d2de6`); chạy thật trên sàn được thay bằng paper trên giá công khai (ADR-019, `docs/plan-p4b.md`).**

**Goal:** Module `trading` chạy thật với OKX Demo Trading (API thật, tiền ảo) theo luồng: nến đóng → chiến lược → risk gate → duyệt (Hub/Telegram) → kiểm lại giá → đặt lệnh có stop-loss trên sàn → đối soát → nhật ký trên Hub. Có kill switch, backtest có golden test, và CI không bao giờ gọi sàn thật.

**Architecture:** Service `trading` theo hexagonal như `learning`: API (đọc nhật ký và tài khoản, bật/tắt kill switch) và `trading-worker` (giữ API key, chạy workflow). Ba Schedule/luồng Temporal: `trading.scan` (mỗi nến 15m đóng) chạy chiến lược và khởi động `TradeWorkflow` cho từng tín hiệu; `TradeWorkflow` chạy risk gate → `request_approval` của P3 → kiểm lại giá → đặt lệnh không retry, timeout thì tra theo `clOrdId`; `trading.sync` (mỗi phút) đối chiếu vị thế trên sàn với nhật ký. `KillSwitchWorkflow` huỷ lệnh, đóng vị thế, chặn lệnh mới. Chiến lược, risk gate và backtest là code thuần `Decimal` trong `domain/`, dùng chung cho backtest và chạy thật.

**Tech Stack:** như P3. **Không thêm dependency Python nào**: OKX API v5 REST bằng `httpx` (đã có), chữ ký HMAC-SHA256 + Base64 bằng `hmac`/`hashlib`/`base64`, chỉ báo và backtest bằng `decimal`. Không dùng `pybit` 5.18 (sync, `requests`), `pandas` 3.1, `polars` 2.2 (float) — ADR-013, ADR-014. Kiểm trên PyPI ngày 22/12/2026.

**Spec:** `docs/spec.md` v1.7: §2, §3.4 (scope), §4 (trading), §4.1, §4.4, §5.1, §8, §9 (P4), §10 (golden test), §10.5, §10.6 (bảng SOLID: `Strategy`, `RiskGate`, `OrderExecutor`, `TradeJournal`, contract test chung), §11.6–11.7, §12.1–12.3.

## Global Constraints

- Mọi ràng buộc ở "Global Constraints" của `plan-p0.md` … `plan-p3.md` vẫn áp dụng (đặc biệt các quy tắc workflow deterministic và `RetryPolicy` rõ ràng của P3).
- **Tiền, giá, khối lượng, phí là `Decimal`** ở mọi lớp, kể cả chỉ báo và backtest. Parse từ chuỗi của sàn bằng `Decimal(str)`, không bao giờ qua `float`. JSON ra Hub là chuỗi (`"97450.5"`). Qua data converter của Temporal: chuỗi (như `ApprovalState`), đổi về `Decimal` ở hai đầu.
- **`trading-worker` là nơi duy nhất cầm API key Bybit** (§4.1). Key là `SecretStr`, đọc từ file `/run/secrets/bybit_api_key` và `/run/secrets/bybit_api_secret` (Docker secret, nguồn `var/secrets/`, gitignored). Key **không bao giờ** là tham số hay kết quả của workflow/activity (Temporal lưu payload vào history), không có trong log, không có trong env của container, không có trong fixture ghi sẵn.
- **P4 chỉ chạy testnet.** `HUB_TRADING_BYBIT_ENVIRONMENT` chỉ nhận `testnet`; giá trị khác bị settings từ chối lúc khởi động (mainnet chỉ mở ở P8 sau cổng chặn off-site backup). Dữ liệu nến **lịch sử** cho backtest lấy từ endpoint public của mainnet (không cần key).
- **CI không gọi sàn thật.** Test adapter Bybit dùng `respx` phát lại JSON ghi sẵn; có test chặn mọi request ra `*.bybit.com` trong pytest (trừ marker `smoke`).
- Activity đặt lệnh và đóng vị thế: `retry_policy=NO_RETRY` (`maximum_attempts=1`). Lỗi hoặc timeout → tra theo `clOrdId`; **không bao giờ gửi lại** (§4.1).
- Mọi lệnh vào vị thế gửi kèm `stopLoss` (và `takeProfit`) trong cùng request (`tpslMode=Full`, `slTriggerBy=MarkPrice`). Không có SL trên sàn sau khi khớp thì đóng ngay vị thế và báo động.
- Risk gate chạy **hai lần**: lúc có tín hiệu (để không hỏi duyệt vô ích) và ngay trước khi đặt lệnh với số liệu mới từ sàn (lần này quyết định). Mọi giới hạn là config `HUB_TRADING_*`, không có số trong code ngoài giá trị mặc định ở `TradingSettings`.
- Ngày nghiệp vụ (giới hạn theo ngày) theo `BUSINESS_TZ` (`Asia/Ho_Chi_Minh`) của `hub_common.temporal.time`; mọi `datetime` lưu và truyền là UTC.
- Scope mới: `trading:read`, `trading:execute`, `trading:kill`. Dev user có cả ba; client `trading-worker` có `approval:create`, `approval:read`, `notify:send`; client `telegram-bot` thêm `trading:kill`.
- Workflow ID: `trading.scan` (Schedule), `trading.trade.<SYMBOL>.<strategy>.<candle-open epoch>`, `trading.sync` (Schedule), `trading.kill-switch.<halt id>`. Task queue `trading`.
- Không thêm dependency (Python hay npm). Cần thì hỏi Khánh.
- **Push và merge: hỏi Khánh trước mỗi lần.** Nhánh `p4-trading`, mỗi task một commit.
- `.claude/settings.json` có thể bị auto mode chặn sửa: khi đó ghi đúng đoạn JSON vào `docs/notes/p4/` và nhờ Khánh dán.

## Review Focus

Năm tình huống spec ngầm đòi hỏi mà dễ hỏng nhất. Mỗi dòng có test ở task sở hữu nó.

1. **Đặt lệnh không rõ kết quả** (httpx timeout, 5xx, worker chết giữa activity, Temporal timeout `start_to_close`): workflow tra `clOrdId`, thấy lệnh thì đi tiếp như đã đặt; không thấy sau đủ số lần tra thì đánh dấu `unknown` và báo động; **không có nhánh nào gửi lại lệnh**. Task 5 (adapter phân loại lỗi), Task 7 (workflow).
2. **Duyệt muộn, giá đã đi**: duyệt ở phút thứ 9 của TTL 10 phút khi giá đã lệch > 0.3% hoặc đã vượt SL → huỷ `cancelled_stale`, không đặt; giới hạn ngày đã chạm trong lúc chờ duyệt → huỷ ở risk gate lần 2. Task 3 (domain), Task 7 (workflow).
3. **Hai tín hiệu cùng cặp cùng lúc** (RSI và price action cùng nến, hoặc nến sau khi lệnh trước chưa đóng): chỉ một lệnh sống mỗi cặp nhờ unique index một phần trên `trades(symbol)`; bên thua là `rejected_by_risk` với lý do `position_open`. Task 6 (integration Postgres, chạy đồng thời).
4. **Kill switch khi một phần hệ thống chết**: Temporal chết → API vẫn ghi `halted` (mọi lệnh mới bị chặn) và trả 503 kèm hướng dẫn gọi lại; gọi lại không tạo hai workflow; worker chết giữa kill switch → chạy tiếp; một `TradeWorkflow` đang chờ duyệt khi kill switch bật → không đặt lệnh dù được duyệt. Task 6, Task 8.
5. **Bí mật lọt ra ngoài**: repr/log của settings và lỗi httpx (URL, header ký), history của mọi workflow đã thu, fixture ghi sẵn không chứa API key, secret hay chữ ký. Task 5 (test quét), Task 10 (quét history thật).

## Quy trình mở và đóng mỗi task

Giống P3, với `docs/learn/p4.md` (viết trong lúc làm) và `docs/notes/p4/task-NN-<tên>.md`. Thêm:

- Gọi `verifier` ở cuối Task 3, 5, 7, 8, 10.
- Task 3, 7 và 8 đánh dấu `# WATCH:` ở mọi chỗ liên quan tiền thật (sizing, làm tròn, retry, đối soát).
- **Việc của Khánh trước Task 5:** tạo tài khoản Bybit testnet, xin USDT test, tạo API key (quyền: Contract – Orders & Positions; **không** quyền rút/chuyển; testnet để trống IP vì IP nhà thay đổi, ghi vào runbook), lưu vào `var/secrets/bybit_api_key` và `var/secrets/bybit_api_secret` (`chmod 600`). Claude không đọc hai file này.
- **Việc của Khánh trước Task 10:** đổi bot token Telegram (còn treo từ P3) và có `HUB_TELEGRAM_*` trong `.env`.

**Nhánh:** `p4-trading` tách từ `main` (`f461f13`). Một PR, merge một lần cuối phase bằng merge commit, **sau khi Khánh đồng ý**.

## Tổng quan task

| # | Task | Model | Phụ thuộc |
|---|---|---|---|
| 0 | Harness P4; rút phần DB chung (service DB thứ 3) | Sonnet | – |
| 1 | Khung service `trading` (DB, API rỗng, Compose, gateway, registry, scope) | Sonnet | 0 |
| 2 | Domain: nến, chỉ báo, 2 chiến lược | Sonnet | 1 |
| 3 | Domain: risk gate, sizing, kiểm lại trước khi đặt | **Opus** | 2 |
| 4 | Backtest, dữ liệu lịch sử, golden test | Sonnet | 3 |
| 4b | Chuyển code Task 1 và 4 sang OKX (settings, tải nến, golden) | Sonnet | 4 |
| 4c | Size lệnh tính cả phí và trượt giá | Sonnet | 4b |
| 5 | Port `Exchange`, `FakeExchange`, contract test, adapter OKX, bí mật | Sonnet (Opus nếu fail 2 lần) | 4c · key OKX Demo cho bước ghi fixture riêng tư |
| 6 | Nhật ký và trạng thái risk (DB), API trading, kill switch phía API | Sonnet | 3, 5 |
| 7 | `TradeWorkflow`: duyệt → kiểm lại → đặt lệnh → đối soát | **Opus** | 5, 6 |
| 8 | Scan, sync, `KillSwitchWorkflow`, worker, CLI | Sonnet (Opus review bước 1) | 7 |
| 8b | Quay lại Bybit testnet (thay adapter OKX) | Sonnet (Opus review) | 8 · key Bybit testnet |
| 9 | FE module `trading`; Telegram `/kill` | Sonnet | 6, 8 |
| 10 | Nghiệm thu OKX Demo: `trading-smoke`, replay, e2e, CI, RAM | Sonnet | 9 |
| 11 | Review bảo mật và risk (Opus), ADR, `learn/p4.md`, đóng phase | Sonnet viết, **Opus** review | 10 |

## Cấu trúc file sau P4 (phần mới)

```
libs/hub_common/src/hub_common/db/migrations.py   # run_migrations(schema) cho alembic env.py (Task 0)
tools/hub_tools/src/hub_tools/testing/service_db.py  # fixture DB đã migrate dùng chung (Task 0)
services/trading/                 # package `trading`, dist `hub-trading`
  CLAUDE.md  alembic.ini  migrations/versions/0001_baseline.py 0002_journal.py
  src/trading/
    domain/market.py indicators.py strategies.py risk.py sizing.py backtest.py journal.py errors.py
    application/ports.py scan.py trade.py sync.py kill_switch.py queries.py
    adapters/okx/{client.py,signing.py,exchange.py,errors.py,history.py}
    adapters/db/{tables.py,trades.py,risk_state.py,snapshots.py}
    adapters/http/{trades.py,account.py,kill_switch.py,manifest.py,problems.py}
    adapters/temporal/{workflows.py,activities.py,schedules.py,cli.py}
    settings.py secrets.py bootstrap.py worker.py
  tests/unit/ integration/ workflow/{histories/} contract/ smoke/
  tests/support/{fake_exchange.py,trading_api.py,builders.py}
  tests/fixtures/{okx/*.json, candles/*.csv, golden/*.json}
web/src/modules/trading/{index.ts,api.ts,JournalPage.tsx,AccountPage.tsx,KillSwitchPanel.tsx}
services/telegram_bot/src/telegram_bot/{domain/kill.py,application/kill.py,adapters/trading_api.py}
docs/adr/{013-exchange-client,014-backtest-decimal,015-trade-lifecycle,016-exchange-secrets}.md
docs/runbooks/trading-okx-demo.md
```

## Hợp đồng API mới

`trading` (gateway `/api/trading/v1/*` → `trading:8000/v1/*`; lỗi RFC 9457 `urn:hub:problem:<slug>`):

| Method, path | Scope | Thành công | Lỗi |
|---|---|---|---|
| `GET /trades?status=&symbol=&limit=&cursor=` | `trading:read` | 200 trang `Trade`, mới nhất trước | – |
| `GET /trades/{id}` | `trading:read` | 200 `Trade` kèm `events` | 404 `trade-not-found` |
| `GET /account` | `trading:read` | 200 `Account` | – |
| `POST /kill-switch` | `trading:kill` | 202 `{halted: true, halt_id, workflow_id}` | 503 `kill-switch-not-started` (đã `halted`, workflow chưa chạy; gọi lại an toàn) |
| `POST /kill-switch/release` | `trading:execute` | 200 `{halted: false}` | 409 `not-halted`; 409 `no-snapshot-after-halt` (chưa có snapshot sau lúc halt); 409 `positions-still-open` (snapshot đó còn vị thế); 409 `trades-still-live` (journal còn lệnh `placing/open/unknown`). Detail chứa mã `snake_case` của điều kiện. *Khánh chốt 22/12/2026.* |

- `Trade`: `{id, symbol, side: "buy"|"sell", strategy, status, candle_open_at, entry_price, stop_loss, take_profit, qty, leverage, client_order_id, exchange_order_id, approval_id, reject_reason, realized_pnl, fees, opened_at, closed_at, created_at}`. Số là chuỗi `Decimal`; trường chưa có là `null`.
- `status`: `rejected_by_risk` · `awaiting_approval` · `declined` (từ chối/hết hạn duyệt) · `cancelled_stale` · `placing` · `open` · `closed` · `failed` (sàn từ chối, chưa có vị thế) · `unknown` (không đối soát được, cần người xem).
- `events`: `[{at, kind, detail: object}]` — nhật ký từng bước (signal, risk, approval, recheck, order, stop_loss_verified, closed, alert).
- `Account`: `{environment: "testnet", snapshot_at, equity, available, positions: [{symbol, side, size, entry_price, mark_price, stop_loss, take_profit, unrealized_pnl}], risk: {halted, halted_at, day, day_start_equity, day_loss_pct, trades_today, limits: {...}}}`. Chưa có snapshot thì `snapshot_at: null`, `positions: []`.

`telegram-bot`: lệnh `/kill` (chỉ `chat_id` chủ) → tin nhắn có nút "Xác nhận kill switch" (`callback_data = "kill:<nonce>"`, nonce sống 60 s) → bot gọi `POST /v1/kill-switch` của `trading` bằng service token scope `trading:kill`.

---

### Task 0: Harness P4 và rút phần DB chung

**Model:** Sonnet. **Mục tiêu:** `trading` là service DB thứ 3 → rút phần lặp (quyết định #15 của P3); chặn Claude đọc bí mật sàn.

**Files:**
- Create: `libs/hub_common/src/hub_common/db/migrations.py`, `tools/hub_tools/src/hub_tools/testing/service_db.py`, test tương ứng
- Modify: `services/{core,learning}/migrations/env.py` (gọi hàm chung), `services/{core,learning}/tests/integration/conftest.py`, `.claude/settings.json` (deny `Read(./var/secrets/**)`, `Edit(./var/secrets/**)`, `Bash(*var/secrets*)`), `tools/hub_tools/tests/unit/test_harness.py`, `docs/learn/harness.md`

**Interfaces:**
- Produces: `def run_migrations(*, schema: str, target_metadata: MetaData | None) -> None` — toàn bộ thân `env.py` hiện tại (async, `version_table_schema=schema`, `include_schemas=False`, đọc `config.attributes["database"]` hoặc `DatabaseSettings()`). `env.py` của mỗi service còn 3 dòng.
- Produces: `def migrated_service_database(service: str, postgres: DockerContainer, migrations_dir: Path) -> DatabaseSettings` (login `<service>_svc`, `alembic upgrade head`); fixture mỗi service gọi nó.

- [x] **Bước 1: Test:** `test_run_migrations_uses_service_schema_for_version_table` (Postgres thật: sau upgrade, bảng `alembic_version` nằm trong schema của service); `test_harness_denies_reading_exchange_secrets` (đọc `.claude/settings.json`, có đủ 3 luật deny); `test_var_secrets_is_ignored_by_git` (`git check-ignore -q var/secrets/bybit_api_key` trả 0).
- [x] **Bước 2: Code**, thay `env.py` và conftest của `core`, `learning`. `make test s=core`, `make test s=learning` xanh, không đổi số test.
- [x] **Bước 3:** `learn/harness.md` mục P4: luật deny mới và lý do (Review Focus 5).
- [x] **Bước 4: Commit** `refactor: share alembic env and migrated test database across services`.

**Tiêu chí xong:** `make check` xanh; `env.py` của hai service không còn code lặp.

---

### Task 1: Khung service `trading` (phần Bybit đổi ở Task 4b)

**Model:** Sonnet. **Mục tiêu:** service rỗng chạy được qua gateway, có schema và menu, theo đúng khuôn `learning`.

**Files:**
- Create: `services/trading/{pyproject.toml,alembic.ini,CLAUDE.md,migrations/env.py,migrations/versions/0001_baseline.py}`, `src/trading/{__init__,settings,bootstrap,py.typed}.py`, `adapters/http/{manifest,problems}.py`, `domain/errors.py`, `tests/{unit/test_manifest.py,unit/test_settings.py,integration/conftest.py,integration/test_migrations.py,smoke/test_trading_through_gateway.py,support/trading_api.py}`
- Modify: root `pyproject.toml` (workspace source, dev dep, `mypy_path`, `pythonpath`), `importlinter` contract (thêm `trading`), `deploy/compose/compose.yaml` (`trading`, `trading-migrate`, profile `trading`, `mem_limit: 128m`), `deploy/traefik/dynamic/{routes,middlewares}.yaml` (`/api/trading/v1`, `strip-trading`), `deploy/registry.yaml` (`{name: trading, url: "http://trading:8000", title: "Giao dịch", icon: chart-candle, order: 30}`), `Makefile` (`seed-dev-user` thêm 3 scope trading), `.env.example`

**Interfaces:**
- Produces: `class TradingSettings(BaseSettings)` (`env_prefix="HUB_TRADING_"`, `frozen=True`) với đúng các mặc định ở bảng "Quyết định đã chốt" #4–#7: `log_level`, `readiness_timeout_seconds`, `core_url`, `request_timeout_seconds`, `bybit_environment: Literal["testnet"] = "testnet"`, `bybit_base_url: str = "https://api-testnet.bybit.com"`, `history_base_url: str = "https://api.bybit.com"`, `recv_window_ms: int = 5000`, `symbols: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")`, `interval_minutes: Literal[15] = 15`, `risk_per_trade: Decimal = Decimal("0.01")`, `max_daily_loss: Decimal = Decimal("0.03")`, `max_trades_per_day: int = 5`, `max_leverage: int = 3`, `max_margin_fraction: Decimal = Decimal("0.20")`, `approval_ttl_seconds: int = 600`, `max_price_drift: Decimal = Decimal("0.003")`, `taker_fee: Decimal = Decimal("0.00055")`, `backtest_slippage: Decimal = Decimal("0.0002")`, `starting_equity: Decimal = Decimal("10000")` (chỉ backtest). Mọi mức % là phân số (`0.01` = 1%).
- Produces: `create_app(settings=None, database=None, auth=None, keys=None) -> FastAPI` như `learning`; manifest menu `[{"Nhật ký lệnh", "/hub/trading/journal"}, {"Tài khoản", "/hub/trading/account"}]`.
- Produces: cây lỗi `TradingError(Exception)` ở `domain/errors.py`; các task sau thêm lớp con.

- [x] **Bước 1: Test:** `test_settings_refuse_mainnet` (`HUB_TRADING_BYBIT_ENVIRONMENT=mainnet` → `ValidationError`); `test_settings_parse_risk_limits_as_decimal` (env `"0.01"` → `Decimal("0.01")`, không phải float); `test_manifest_lists_journal_and_account`; `test_migrations_up_and_down` (như `learning`); smoke `test_trading_health_through_gateway` và `test_trading_requires_token` (401 không có token).
- [x] **Bước 2: Code** theo khuôn `learning` (dùng `run_migrations` và `migrated_service_database` của Task 0).
- [x] **Bước 3: Chạy thật:** `make up profile="web learning trading"`, `make smoke` xanh; Hub hiện mục "Giao dịch" với trạng thái `available`.
- [x] **Bước 4: Commit** `feat(trading): service skeleton behind the gateway`.

**Tiêu chí xong:** `make check` xanh; `trading` có trong menu; `import-linter` kiểm `trading`.

---

### Task 2: Domain: nến, chỉ báo, 2 chiến lược

**Model:** Sonnet. **Mục tiêu:** chiến lược là hàm thuần trên dãy nến `Decimal`, test được bằng tay và bằng hypothesis.

**Files:**
- Create: `src/trading/domain/{market,indicators,strategies}.py`, `tests/unit/{test_indicators,test_rsi_trend,test_breakout_retest,test_strategy_registry}.py`, `tests/support/builders.py` (`candles_from_closes(...)`, `candle(...)`)

**Interfaces:**
- Produces (`market.py`): `class Side(StrEnum): BUY="buy"; SELL="sell"`; `@dataclass(frozen=True, slots=True, kw_only=True) class Candle: symbol: str; open_at: datetime; open: Decimal; high: Decimal; low: Decimal; close: Decimal; volume: Decimal`; `class Signal`: `symbol, side, strategy: str, candle_open_at: datetime, entry: Decimal, stop_loss: Decimal, take_profit: Decimal` (entry = close của nến tín hiệu); `@dataclass(...) class InstrumentRules: symbol, tick_size, qty_step, min_qty, max_leverage: Decimal`.
- Produces (`indicators.py`): `def rsi(closes: Sequence[Decimal], period: int = 14) -> list[Decimal | None]` (Wilder; khi trung bình lỗ = 0 và lãi = 0 trả `50`, lỗ = 0 trả `100`); `def ema(values, period) -> list[Decimal | None]` (seed = SMA của `period` giá trị đầu); `def atr(candles, period=14) -> list[Decimal | None]` (Wilder). Phần tử chưa đủ dữ liệu là `None`.
- Produces (`strategies.py`): `class Strategy(Protocol): name: str; required_candles: int; def evaluate(self, candles: Sequence[Candle]) -> Signal | None` (chỉ nhìn nến cuối là nến **đã đóng**); `RsiTrend` (`name="rsi_trend"`, `required_candles=215`) và `BreakoutRetest` (`name="breakout_retest"`, `required_candles=27`); `STRATEGIES: Mapping[str, Strategy]`. Quy tắc chính xác ở quyết định #8, #9; tham số là hằng số có tên ở đầu module.

- [x] **Bước 1: Test** (dán dòng FAIL vào `progress.md`):

```python
def test_rsi_matches_wilder_reference_series() -> (
    None
): ...  # chuỗi 15 giá trong sách Wilder, RSI(14) ≈ 70.53 (quantize 0.01)
@given(closes=st.lists(decimals(min=1, max=10**6), min_size=15, max_size=300))
def test_rsi_is_between_0_and_100(closes) -> None: ...
def test_rsi_of_flat_series_is_50() -> None: ...
def test_ema_seeds_with_sma() -> None: ...
def test_atr_uses_previous_close_for_gaps() -> None: ...
def test_rsi_trend_goes_long_when_rsi_crosses_up_30_above_ema200() -> (
    None
): ...  # SL = entry - 1.5*ATR, TP = entry + 2*(entry-SL)
def test_rsi_trend_ignores_cross_below_ema200() -> None: ...
def test_rsi_trend_goes_short_when_rsi_crosses_down_70_below_ema200() -> None: ...
def test_breakout_retest_goes_long_on_retest_within_five_candles() -> None: ...
def test_breakout_retest_ignores_retest_after_five_candles() -> None: ...
def test_breakout_retest_ignores_retest_that_closes_back_inside() -> None: ...
def test_breakout_retest_puts_stop_below_retest_low() -> None: ...
def test_strategy_with_too_few_candles_returns_none() -> None: ...
def test_registry_has_both_strategies_by_name() -> None: ...
```
- [x] **Bước 2: Code.** Thêm `test_domain_has_no_float` (quét AST `src/trading/domain/`: không có lời gọi `float(` và không có literal số thực) để chặn float lọt vào về sau.
- [x] **Bước 3: Commit** `feat(trading): indicators and two strategies on Decimal candles`.

**Tiêu chí xong:** coverage `domain/` ≥ 95% cho 3 module; mypy strict sạch.

---

### Task 3: Domain: risk gate, sizing, kiểm lại trước khi đặt

**Model:** Opus. **Mục tiêu:** mọi giới hạn §4.1 là một hàm thuần có test cho từng giới hạn; làm tròn theo hướng an toàn.

**Files:**
- Create: `src/trading/domain/{risk,sizing}.py`, `tests/unit/{test_risk_gate,test_sizing,test_recheck}.py`

**Interfaces:**
- Produces: `@dataclass(...) class RiskLimits: risk_per_trade, max_daily_loss, max_margin_fraction: Decimal; max_trades_per_day, max_leverage: int` (dựng từ `TradingSettings` ở bootstrap).
- Produces: `@dataclass(...) class RiskContext: equity: Decimal; day_start_equity: Decimal; trades_today: int; open_symbols: frozenset[str]; halted: bool`. `open_symbols` là các cặp **có vị thế trên sàn** (không tính dòng `trades` đang chờ): lệnh đang chờ duyệt đã được unique index ở DB chặn (Task 6), và risk gate lần 2 không được tự chặn chính lệnh của nó. `trades_today` đếm `placing/open/closed/unknown`, nên lệnh đang xét (`awaiting_approval`) không bị tính.
- Produces: `class RejectReason(StrEnum)`: `HALTED`, `DAILY_LOSS_LIMIT`, `DAILY_TRADE_LIMIT`, `POSITION_OPEN`, `INVALID_STOP`, `SIZE_BELOW_MINIMUM`, `STALE_PRICE`, `STOP_ALREADY_HIT`.
- Produces: `@dataclass(...) class OrderPlan: symbol, side, qty, leverage: int, entry_reference, stop_loss, take_profit, risk_amount: Decimal`; `@dataclass(...) class Rejected: reason: RejectReason; detail: str`.
- Produces: `def evaluate_risk(signal: Signal, context: RiskContext, rules: InstrumentRules, limits: RiskLimits) -> OrderPlan | Rejected` — thứ tự kiểm (dừng ở lỗi đầu tiên): halted → `day_start_equity - equity ≥ max_daily_loss × day_start_equity` → `trades_today ≥ max_trades_per_day` → `symbol ∈ open_symbols` → SL sai phía hoặc khoảng cách 0 → sizing.
- Produces (`sizing.py`): `def position_size(*, equity, entry, stop_loss, rules, limits) -> tuple[Decimal, int]` (qty, leverage): `qty_risk = equity × risk_per_trade / |entry − stop_loss|`; `leverage = min(limits.max_leverage, int(rules.max_leverage))`; `qty_margin = equity × max_margin_fraction × leverage / entry`; `qty = min(qty_risk, qty_margin)` làm tròn **xuống** theo `qty_step`; `< min_qty` → `SIZE_BELOW_MINIMUM`. `def round_stop(price, side, tick) -> Decimal` (SL làm tròn **ra xa** entry), `def round_target(price, side, tick)` (TP làm tròn **về phía** entry).
- Produces: `def recheck_before_order(signal: Signal, last_price: Decimal, max_drift: Decimal) -> Rejected | None` — `|last − entry| / entry > max_drift` → `STALE_PRICE`; long và `last ≤ stop_loss` (short: `≥`) → `STOP_ALREADY_HIT` (kiểm trước drift).

- [x] **Bước 1: Test** — một test cho mỗi giới hạn, tên theo hành vi:

```python
def test_order_rejected_when_halted() -> None: ...
def test_order_rejected_when_daily_loss_limit_reached() -> (
    None
): ...  # equity 9700, start 10000, max 3% → bị chặn; 9701 → qua
def test_order_rejected_when_daily_trade_limit_reached() -> None: ...  # 5 lệnh → lệnh thứ 6 bị chặn
def test_order_rejected_when_symbol_already_has_a_position() -> None: ...
def test_order_rejected_when_stop_on_wrong_side() -> None: ...
def test_size_risks_one_percent_of_equity_at_stop() -> (
    None
): ...  # equity 10000, entry 100, SL 98 → qty 50 trước khi chặn ký quỹ
def test_size_capped_by_margin_fraction_and_leverage() -> (
    None
): ...  # SL rất gần → qty theo 20% × 3x
def test_size_rounds_down_to_qty_step() -> None: ...
def test_size_below_min_qty_is_rejected() -> None: ...
def test_leverage_never_exceeds_instrument_or_config_limit() -> None: ...
def test_stop_rounds_away_from_entry_and_target_towards_entry() -> None: ...
@given(...)
def test_loss_at_stop_never_exceeds_risk_per_trade(
    equity, entry, stop, step
) -> None: ...  # qty × |entry−SL| ≤ equity × 1%
def test_recheck_cancels_when_price_drifted_more_than_limit() -> (
    None
): ...  # 0.31% → STALE_PRICE; 0.29% → None
def test_recheck_cancels_when_stop_already_hit() -> None: ...
```
- [x] **Bước 2: Code.** `# WATCH:` ở chỗ làm tròn và ở công thức lỗ ngày (dùng equity gồm lỗ chưa chốt).
- [x] **Bước 3:** `docs/learn/p4.md` mục "Risk gate": bảng giới hạn → test chặn nó.
- [x] **Bước 4: Commit** `feat(trading): risk gate, position sizing and pre-order recheck`. Gọi `verifier`.

**Tiêu chí xong:** coverage `risk.py`, `sizing.py` 100% nhánh; property test chạy ≥ 500 ví dụ.

---

### Task 4: Backtest, dữ liệu lịch sử, golden test (dữ liệu Bybit đổi sang OKX ở Task 4b)

**Model:** Sonnet. **Mục tiêu:** chạy **cùng** `Strategy` và `evaluate_risk` trên dữ liệu lịch sử, có phí và trượt giá; kết quả cố định được khoá bằng golden file.

**Files:**
- Create: `src/trading/domain/backtest.py`, `src/trading/adapters/bybit/history.py` (tải nến public), `src/trading/adapters/candles_csv.py`, `src/trading/adapters/temporal/cli.py` (lệnh `download-candles`, `backtest`; Task 8 thêm lệnh khác), `tests/unit/{test_backtest_engine,test_backtest_metrics,test_candles_csv}.py`, `tests/unit/test_backtest_golden.py`, `tests/fixtures/candles/BTCUSDT_15m_2026-11.csv`, `tests/fixtures/golden/BTCUSDT_15m_2026-11_{rsi_trend,breakout_retest}.json`
- Modify: `Makefile` (`trading-candles symbol= start= end=`, `backtest strategy= symbol= file=`, `backtest-golden`)

**Interfaces:**
- Produces: `@dataclass(...) class BacktestConfig: limits: RiskLimits; rules: InstrumentRules; starting_equity, taker_fee, slippage: Decimal`; `@dataclass(...) class BacktestTrade: side, entry_at, exit_at, entry, exit, qty, pnl, fees, exit_reason: Literal["stop_loss","take_profit","end_of_data"]`; `@dataclass(...) class BacktestReport: trades: tuple[BacktestTrade, ...]; final_equity, net_pnl, win_rate, profit_factor, expectancy, max_drawdown: Decimal` (`profit_factor` là `None` khi không có lệnh thua).
- Produces: `def run_backtest(candles: Iterable[Candle], strategy: Strategy, config: BacktestConfig) -> BacktestReport` — quy tắc mô phỏng ở quyết định #10. `def report_to_json(report) -> dict[str, object]` (số là chuỗi, ổn định thứ tự).
- Produces: `async def download_candles(http: httpx.AsyncClient, *, symbol, start: datetime, end: datetime) -> AsyncIterator[Candle]` (`GET /v5/market/kline`, `category=linear`, `interval=15`, `limit=1000`, phân trang theo thời gian, bỏ nến chưa đóng); `def read_candles_csv(path) -> Iterator[Candle]`, `def write_candles_csv(path, candles)`.

- [x] **Bước 1: Test engine bằng kịch bản tính tay** (vài chục nến dựng bằng builder):

```python
def test_entry_fills_at_next_candle_open_plus_slippage() -> None: ...
def test_stop_loss_exit_when_low_touches_stop() -> None: ...
def test_both_stop_and_target_in_one_candle_counts_as_stop() -> None: ...
def test_fees_charged_on_entry_and_exit_notional() -> None: ...
def test_no_new_entry_while_a_position_is_open() -> None: ...
def test_daily_loss_limit_blocks_entries_until_next_business_day() -> (
    None
): ...  # ngày theo Asia/Ho_Chi_Minh
def test_open_position_closes_at_end_of_data() -> None: ...
def test_metrics_win_rate_profit_factor_expectancy_drawdown() -> None: ...  # bộ 4 lệnh tính tay
def test_csv_round_trip_keeps_decimal_strings() -> None: ...
```
- [x] **Bước 2: Code** engine (generator, không nạp hết vào list ngoài cửa sổ `required_candles`).
- [x] **Bước 3: Dữ liệu thật:** `make trading-candles symbol=BTCUSDT start=2026-11-01 end=2026-12-01 out=services/trading/tests/fixtures/candles/BTCUSDT_15m_2026-11.csv` (mainnet public, không key; 2 880 dòng). Ghi nguồn và ngày tải trong header CSV comment hoặc `fixtures/README.md`.
- [x] **Bước 4: Golden:** `make backtest-golden` sinh hai file JSON; `test_backtest_golden.py` so **bằng nhau tuyệt đối** với `report_to_json`. `# WATCH:` đổi quy tắc mô phỏng thì phải chạy lại `make backtest-golden` và giải thích diff trong commit. Dán số liệu (số lệnh, win rate, PF, DD) của hai chiến lược vào `progress.md` — chỉ để ghi nhận, **không** là tiêu chí xong.
- [x] **Bước 5: Commit** `feat(trading): Decimal backtest with golden results`.

**Tiêu chí xong:** golden test xanh và tái lập (chạy 2 lần cùng kết quả); `make backtest strategy=rsi_trend file=...` in báo cáo.

---

### Task 4b: Chuyển code Task 1 và 4 sang OKX

**Model:** Sonnet. **Mục tiêu:** spec v1.8 đổi sàn sang OKX Demo; phần đã làm ở Task 1 và 4 còn mang tên và endpoint Bybit. Sửa cho khớp trước khi viết adapter (Task 5). Domain (Task 2, 3) không đổi.

**Files:**
- Modify: `src/trading/settings.py` (+ test), `.env.example`, `src/trading/adapters/bybit/history.py` → `src/trading/adapters/okx/history.py` (+ test), `src/trading/adapters/temporal/cli.py`, `Makefile` (`trading-candles`, `backtest-golden`), `tests/fixtures/candles/` và `tests/fixtures/golden/` (tải lại, sinh lại), `services/trading/CLAUDE.md`, `docs/learn/p4.md`, `docs/notes/p4/task-04b-okx.md`

**Interfaces:**
- `TradingSettings`: bỏ `bybit_environment`, `bybit_base_url`, `history_base_url`, `recv_window_ms`; thêm `okx_environment: Literal["demo"] = "demo"`, `okx_base_url: str = "https://openapi.okx.com"` (REST demo theo tài liệu OKX), `history_base_url: str = "https://www.okx.com"` (dữ liệu public, không header demo); `symbols: tuple[str, ...] = ("BTC-USDT-SWAP", "ETH-USDT-SWAP")`; `taker_fee` theo quyết định #7. Test `test_settings_refuse_live` thay `test_settings_refuse_mainnet`.
- `async def download_candles(http, *, symbol, start, end) -> AsyncIterator[Candle]`: `GET /api/v5/market/history-candles` (`instId`, `bar=15m`, `limit=300`, phân trang lùi bằng `after=<ts nhỏ nhất trang trước>`), chỉ lấy `confirm == "1"`, lọc `start ≤ open_at < end`, tăng dần, không trùng. Lỗi `code != "0"` → exception có kiểu của trading.
- File `<csv>.instrument.json` lấy từ `GET /api/v5/public/instruments?instType=SWAP&instId=...`, ghi `InstrumentRules` **đơn vị coin**: `qty_step = lotSz × ctVal`, `min_qty = minSz × ctVal`, `tick_size = tickSz`, `max_leverage = lever`.

- [x] **Bước 1: Test** (sửa test cũ trước, xem FAIL): downloader đọc dòng OKX `[ts,o,h,l,c,vol,volCcy,volCcyQuote,confirm]`, bỏ nến `confirm == "0"`, phân trang không hở không trùng; instrument đổi contract → coin (`ctVal 0.01`, `lotSz 0.01`, `minSz 0.01` → `qty_step 0.0001`); settings từ chối `HUB_TRADING_OKX_ENVIRONMENT=live`.
- [x] **Bước 2: Code** và đổi tên; không còn chữ `bybit` trong `services/trading/` (test `test_no_bybit_left` quét `src/`).
- [x] **Bước 3: Dữ liệu thật:** `make trading-candles symbol=BTC-USDT-SWAP start=2026-11-01 end=2026-12-01 out=services/trading/tests/fixtures/candles/BTC-USDT-SWAP_15m_2026-11.csv`; xoá fixture Bybit cũ; `make backtest-golden` sinh lại hai golden; chạy golden 2 lần. Dán số liệu mới vào `progress.md` (chỉ ghi nhận).
- [x] **Bước 4: Commit** `refactor(trading): switch settings and history data to OKX`.

**Tiêu chí xong:** `make check` xanh; golden mới tái lập; `grep -ri bybit services/trading/src` rỗng.

---

### Task 4c: Size lệnh tính cả phí và trượt giá

**Model:** Sonnet. **Mục tiêu:** Khánh chốt 22/12/2026: mức 1% mỗi lệnh là trần lỗ **thật**, gồm phí hai chiều và trượt giá, không chỉ khoảng cách entry → SL.

**Files:**
- Modify: `src/trading/domain/sizing.py`, `src/trading/domain/risk.py`, `src/trading/adapters/temporal/cli.py`, `tests/support/builders.py`, test của sizing và risk, golden (`make backtest-golden` sinh lại), `docs/notes/p4/task-04c-sizing-costs.md`, `docs/learn/p4.md`

**Interfaces:**
- `RiskLimits` thêm `taker_fee: Decimal` và `slippage: Decimal` (phân số, `0.0005` = 0.05%). Bootstrap/CLI lấy từ `TradingSettings.taker_fee` và `TradingSettings.backtest_slippage` (giữ tên setting, không đổi env).
- `position_size` giữ chữ ký; rủi ro mỗi đơn vị = `abs(entry - stop_loss) + (limits.taker_fee + limits.slippage) * (entry + stop_loss)` — phí và trượt giá ở cả lúc vào (theo `entry`) và lúc ra ở SL (theo `stop_loss`). `qty_risk = equity * risk_per_trade / per_unit_risk`, vẫn `ROUND_FLOOR`.
- `OrderPlan.risk_amount` = `qty * per_unit_risk` (cùng công thức, một hàm `per_unit_risk(entry, stop_loss, limits) -> Decimal` trong `sizing.py` dùng chung).

- [x] **Bước 1: Test (xem FAIL):** `test_size_includes_fees_and_slippage_in_risk` (equity 10000, risk 0.01, entry 100, SL 99, fee 0.0005, slippage 0.0002, step 0.001 → per-unit 1 + 0.0007 × 199 = 1.1393 → qty = floor(100 / 1.1393) theo step 0.001 = 87.773); `test_loss_at_stop_including_costs_never_exceeds_risk_budget` (hypothesis: `qty * per_unit_risk(...) <= equity * risk_per_trade`); `test_order_plan_risk_amount_includes_costs`; test cũ với fee = slippage = 0 giữ kết quả.
- [x] **Bước 2: Code.** Không đổi thứ tự kiểm tra của risk gate.
- [x] **Bước 3:** `make backtest-golden`, chạy golden 2 lần, ghi số liệu mới vào `progress.md`.
- [x] **Bước 4: Commit** `feat(trading): size positions with fees and slippage in the risk budget`.

**Tiêu chí xong:** `make check` xanh; property test chứng minh lỗ ở SL gồm chi phí ≤ 1% equity.

---

### Task 5: Port `Exchange`, `FakeExchange`, contract test, adapter OKX, bí mật

**Model:** Sonnet (Opus nếu fail 2 lần). **Cần trước:** Task 4b; key OKX Demo của Khánh trong `var/secrets/` (3 file). **Mục tiêu:** hai adapter thay nhau được (LSP), phân loại lỗi đúng để Task 7 quyết định đối soát; key không lọt đâu cả.

**Files:**
- Create: `src/trading/application/ports.py`, `src/trading/adapters/okx/{signing,client,exchange,errors}.py`, `src/trading/secrets.py`, `tests/support/fake_exchange.py`, `tests/contract/{conftest.py,test_exchange_contract.py}`, `tests/unit/{test_signing,test_okx_errors,test_secrets_never_leak}.py`, `tests/fixtures/bybit/*.json`, `tests/conftest.py` (chặn mạng ra `*.bybit.com`)
- Modify: `deploy/compose/compose.yaml` (khối `secrets:` từ `../../var/secrets/okx_api_{key,secret,passphrase}`; service `trading-worker` cùng image, profile `trading`, chỉ nó gắn ba secret; chưa có `command` worker — Task 8 thêm), `hub_common.log` (processor che khoá tên `*secret*`, `*api_key*`, `*passphrase*`, `*sign*`, `authorization`) + test, `.env.example`

**Interfaces:**
- Produces (port, `application/ports.py`; ISP §10.6):
  - `class MarketDataReader(Protocol)`: `async def closed_candles(self, symbol: str, *, limit: int) -> list[Candle]`; `async def last_price(self, symbol: str) -> Decimal`; `async def instrument(self, symbol: str) -> InstrumentRules`.
  - `class OrderPlacer(Protocol)`: `async def set_leverage(self, symbol: str, leverage: int) -> None` (đã đúng mức thì không lỗi); `async def place_entry(self, order: EntryOrder) -> PlacedOrder`; `async def close_position(self, symbol: str, client_order_id: str) -> PlacedOrder` (đóng **toàn bộ** vị thế của cặp bằng market, huỷ luôn TP/SL gắn kèm; OKX `close-position` không trả trạng thái khớp nên adapter tra lại theo `client_order_id`); `async def find_order(self, symbol: str, client_order_id: str) -> PlacedOrder | None` (tìm cả lệnh mở và lịch sử); `async def cancel_all(self) -> int`.
  - `class PositionReader(Protocol)`: `async def positions(self) -> list[Position]`; `async def equity(self) -> AccountBalance`; `async def closed_pnl(self, symbol: str, *, since: datetime) -> list[ClosedPnl]`.
  - Dataclass (domain `market.py`): `EntryOrder{symbol, side, qty, stop_loss, take_profit, client_order_id}`, `PlacedOrder{client_order_id, exchange_order_id, status: Literal["new","filled","partially_filled","cancelled","rejected"], filled_qty, avg_price: Decimal | None}`, `Position{symbol, side, size, entry_price, mark_price, stop_loss: Decimal | None, take_profit: Decimal | None, unrealized_pnl}`, `AccountBalance{equity, available}`, `ClosedPnl{symbol, order_id, closed_at, qty, entry_price, exit_price, pnl}`.
- Produces (lỗi, `domain/errors.py`): `ExchangeUnavailable(TradingError)` (mạng, HTTP 5xx, `code` 50011 rate limit, 50001/50004/50013 hệ thống bận hoặc timeout phía sàn: **thử lại được**); `ExchangeRejected(TradingError)` (`code`/`sCode` nghiệp vụ, ví dụ 51008 thiếu margin, kèm `code`, `message`: **không** thử lại); `ExchangeAuthFailed(TradingError)` (50102 lệch giờ, 50103–50105 thiếu header, 50111–50114 key/chữ ký/passphrase sai: không thử lại, báo động); `OrderOutcomeUnknown(TradingError)` — **chỉ** `place_entry`/`close_position` ném: timeout đọc, đứt kết nối sau khi gửi, 5xx, `ExchangeUnavailable` khi đã gửi request. `# WATCH:` lỗi kết nối **trước** khi gửi (`httpx.ConnectError`) vẫn là `OrderOutcomeUnknown` — không đoán, cứ tra. Mã lỗi cụ thể đối chiếu lại bằng fixture ghi thật ở Bước 1.
- Produces (`signing.py`): `def sign(*, secret: SecretStr, timestamp: str, method: str, request_path: str, body: str) -> str` — Base64 của HMAC-SHA256 trên `timestamp + method + request_path + body` (`timestamp` ISO 8601 UTC có mili giây, ví dụ `2020-12-08T09:08:57.715Z`; `method` viết hoa; `request_path` gồm cả query string với GET; `body` là chuỗi JSON **đúng như được gửi**, rỗng với GET). `def okx_timestamp(now: datetime) -> str`.
- Produces (`client.py`): `class OkxClient` (một `httpx.AsyncClient`, `base_url = settings.okx_base_url` = `https://openapi.okx.com`, `timeout=request_timeout_seconds`, **luôn** gửi header `x-simulated-trading: 1` khi `okx_environment == "demo"`): `get(path, params, *, private: bool)`, `post(path, body)`; header `OK-ACCESS-KEY`, `OK-ACCESS-SIGN`, `OK-ACCESS-TIMESTAMP`, `OK-ACCESS-PASSPHRASE`. HTTP 200 với `code != "0"` (hoặc `sCode != "0"` ở từng phần tử `data` khi đặt/huỷ lệnh) được map như trên. Không bao giờ đưa header ký vào exception hay log.
- Produces (`exchange.py`): `class OkxExchange` hiện thực cả 3 port, API v5 (đã đối chiếu tài liệu OKX ngày 22/12/2026): `GET /api/v5/market/candles` (`bar=15m`, `limit` ≤ 300, dòng `[ts,o,h,l,c,vol,volCcy,volCcyQuote,confirm]`, mới nhất trước; chỉ lấy `confirm == "1"`), `GET /api/v5/market/ticker` (`last`), `GET /api/v5/public/instruments` (`instType=SWAP`; `InstrumentRules` đổi sang **đơn vị coin**: `qty_step = lotSz × ctVal`, `min_qty = minSz × ctVal`, `tick_size = tickSz`, `max_leverage = lever`), `GET /api/v5/account/config` (lúc khởi động: `posMode` phải là `net_mode`, khác thì lỗi rõ ràng, không tự đổi), `POST /api/v5/account/set-leverage` (`instId`, `lever`, `mgnMode=cross`), `POST /api/v5/trade/order` (`tdMode=cross`, `side`, `ordType=market`, `sz` = **số contract** = `qty / ctVal`, `clOrdId`, `attachAlgoOrds=[{slTriggerPx, slOrdPx: "-1", slTriggerPxType: "mark", tpTriggerPx, tpOrdPx: "-1", tpTriggerPxType: "mark"}]`), `GET /api/v5/trade/order` (`instId`, `clOrdId`; không thấy thì `GET /api/v5/trade/orders-history` lọc theo `clOrdId`), `POST /api/v5/trade/close-position` (`instId`, `mgnMode=cross`, `autoCxl=true`, `clOrdId`), huỷ hết: `GET /api/v5/trade/orders-pending` + `POST /api/v5/trade/cancel-batch-orders` (theo lô) và `GET /api/v5/trade/orders-algo-pending` + `POST /api/v5/trade/cancel-algos` (OKX không có cancel-all cho SWAP; `mass-cancel` chỉ cho OPTION), `GET /api/v5/account/positions` (`pos` là contract, net mode: dương = long, âm = short), SL của vị thế đọc từ `orders-algo-pending` (`ordType=oco,conditional`) vì `closeOrderAlgo` có thể rỗng với TP/SL gắn kèm, `GET /api/v5/account/balance` (`details[ccy=USDT]`: `eq` → equity, `availBal` → available; **không** dùng `totalEq` vì tính bằng USD), `GET /api/v5/account/positions-history` (`realizedPnl`, `fee`, `closeAvgPx`, `uTime`; giữ 3 tháng). `# WATCH:` mọi chỗ đổi contract ↔ coin nằm trong adapter, domain chỉ biết coin.
- Produces (`secrets.py`): `class OkxCredentials(BaseSettings)` (`secrets_dir="/run/secrets"`, `api_key`, `api_secret`, `passphrase`: `SecretStr`, đọc từ file `okx_api_key`, `okx_api_secret`, `okx_api_passphrase`); `repr` không lộ giá trị.
- Produces (`tests/support/fake_exchange.py`): `FakeExchange` hiện thực 3 port trong bộ nhớ; khớp market tức thì tại `last_price`; có núm điều khiển cho test: `fail_next_place(with_=OrderOutcomeUnknown, after_accept: bool)`, `set_price(symbol, price)`, `hit_stop(symbol)`, `drop_stop_loss_on_next_fill()`.

- [ ] **Bước 1: Ghi dữ liệu:** `docker compose run --rm trading-worker python -m trading.adapters.temporal.cli record-fixtures --out /fixtures` (bind mount tạm `tests/fixtures/okx`; key chỉ ở container đó) với một lệnh nhỏ nhất trên **OKX Demo**: ticker, instruments, candles, account/config, set-leverage, trade/order (BTC-USDT-SWAP `minSz`, có SL/TP gắn kèm), tra theo `clOrdId`, orders-algo-pending, positions, balance, huỷ hết, close-position, positions-history, và một lỗi `sCode` thật (sz dưới min). Lệnh tự xoá `uid`, `acctId`, mọi header, và **từ chối ghi** nếu chuỗi key, secret hoặc passphrase xuất hiện trong output. Test `test_fixtures_contain_no_secrets` quét thư mục tìm `OK-ACCESS-`, `apiKey`, `passphrase` và chuỗi Base64 44 ký tự kết thúc bằng `=` (dạng chữ ký). **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
  - Làm xong (22/12, không cần key): ghi **public** (ticker, candles, instruments của hai symbol) bằng `record-fixtures --public-only`, lệnh `record-fixtures` đã viết đủ; fixture private viết tay từ tài liệu OKX (`"_source": "docs"`). **Chưa xong:** chạy phần private với key (chờ key OKX của Khánh), rồi thay các file `docs` bằng bản `recorded`.
- [x] **Bước 2: Test**:

```python
# tests/contract/test_exchange_contract.py — tham số hoá: FakeExchange và OkxExchange(respx phát lại fixture)
async def test_closed_candles_are_ascending_and_exclude_the_open_candle(exchange) -> None: ...
async def test_place_entry_returns_filled_order_with_link_id(exchange) -> None: ...
async def test_position_after_entry_carries_stop_loss(exchange) -> None: ...
async def test_find_order_by_link_id_returns_none_when_absent(exchange) -> None: ...
async def test_set_leverage_twice_is_not_an_error(exchange) -> None: ...
async def test_cancel_all_then_close_leaves_no_position(exchange) -> None: ...
async def test_rejected_order_raises_exchange_rejected_with_code(exchange) -> None: ...
# unit
def test_signature_matches_okx_documented_example() -> (
    None
): ...  # prehash timestamp+method+path+body, Base64
def test_post_signature_covers_exact_body_bytes() -> None: ...
async def test_read_timeout_on_place_entry_is_outcome_unknown() -> None: ...
async def test_connect_error_on_place_entry_is_outcome_unknown() -> None: ...
async def test_read_timeout_on_last_price_is_exchange_unavailable() -> None: ...
async def test_rate_limit_code_is_exchange_unavailable() -> None: ...
async def test_invalid_key_code_is_auth_failed() -> None: ...
def test_credentials_repr_hides_values() -> None: ...
async def test_logged_errors_contain_no_key_secret_or_signature(
    caplog,
) -> None: ...  # Review Focus 5
def test_pytest_blocks_real_okx_hosts() -> None: ...
```
- [x] **Bước 3: Code** port → lỗi → signing → client → exchange → Fake → contract.
- [ ] **Bước 4: Chạy thật:** `docker compose run --rm trading-worker python -m trading.adapters.temporal.cli inspect` (in số dư và vị thế dạng JSON, không có key). `docker inspect` container không có biến chứa key (dán lệnh kiểm vào `progress.md`). **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
  - Chưa chạy: cần key (chờ key OKX của Khánh). Lệnh `inspect` đã viết. Phần cấu hình không-key đã kiểm bằng `docker compose config` và `test_compose_secrets.py`.
- [x] **Bước 5:** ADR-013 (adapter OKX tự viết trên httpx; vì sao đổi từ Bybit: tài khoản bị chặn theo khu vực, spec v1.8), ADR-016 (Docker secret, đường sang SOPS ở P6). `docs/runbooks/trading-okx-demo.md`: tạo key demo, position mode net, quyền, xoay key, xoá key khi lộ.
- [x] **Bước 6: Commit** `feat(trading): exchange ports, fake and OKX v5 adapters with shared contract tests`. Gọi `verifier`.

**Tiêu chí xong:** contract test xanh cho cả hai adapter; CI không có request thật; test lộ bí mật xanh.

---

### Task 6: Nhật ký, trạng thái risk, API trading, kill switch phía API

**Model:** Sonnet. **Mục tiêu:** DB là sự thật của vòng đời lệnh; một lệnh sống mỗi cặp được bảo đảm ở DB; Hub đọc được nhật ký và tài khoản; kill switch chặn lệnh ngay cả khi Temporal chết.

**Files:**
- Create: `migrations/versions/0002_journal.py`, `src/trading/domain/journal.py`, `src/trading/application/{trade,queries,kill_switch}.py` (use case phía DB), `src/trading/adapters/db/{tables,trades,risk_state,snapshots}.py`, `src/trading/adapters/http/{trades,account,kill_switch}.py`, `tests/unit/test_journal.py`, `tests/integration/{test_trades_repository,test_one_live_trade_per_symbol,test_risk_state,test_trades_api,test_account_api,test_kill_switch_api}.py`
- Modify: `adapters/http/problems.py`, `bootstrap.py`, `.env.example`

**Interfaces:**
- Produces (bảng, schema `trading`):
  - `trades` (các cột của `Trade` ở "Hợp đồng API", `version int`); **unique index một phần** `uq_trades_live_symbol ON trades(symbol) WHERE status IN ('awaiting_approval','placing','open','unknown')`; unique `(symbol, strategy, candle_open_at)`; unique `client_order_id`.
  - `trade_events(id, trade_id FK, at, kind, detail jsonb)`.
  - `risk_days(day date PK, start_equity numeric)`; `halt_state(id smallint PK = 1, halted bool, halt_id uuid, halted_at, halted_by, released_at)`; `account_snapshot(id smallint PK = 1, taken_at, equity, available, positions jsonb)`.
  - Mọi cột tiền là `numeric` (không `float8`).
- Produces (domain `journal.py`): `class TradeStatus(StrEnum)` như hợp đồng; `def can_transition(src: TradeStatus, dst: TradeStatus) -> bool` (bảng chuyển trạng thái ở quyết định #12); `class InvalidTransition(TradingError)`.
- Produces (port `TradeJournal(Protocol)`, `application/ports.py`):
  - `async def open_signal(self, signal: Signal, *, now: datetime) -> uuid.UUID | Rejected` — insert `awaiting_approval`; vi phạm `uq_trades_live_symbol` → ghi dòng `rejected_by_risk` (`POSITION_OPEN`) và trả `Rejected`; trùng `(symbol, strategy, candle)` → trả id cũ (idempotent cho retry activity).
  - `async def record_rejection(self, signal, rejected: Rejected, *, now) -> uuid.UUID`.
  - `async def transition(self, trade_id, to: TradeStatus, *, event: str, detail: Mapping[str, str], now, fields: TradeFields | None = None) -> None` — kiểm `can_transition`, ghi event cùng transaction; `TradeFields{qty, leverage, client_order_id, exchange_order_id, approval_id, entry_price, reject_reason, realized_pnl, fees, opened_at, closed_at}` (tất cả optional).
  - `async def live_trades(self) -> list[TradeRef]`; `async def trades_today(self, day: date) -> int` (đếm `placing/open/closed/unknown`).
- Produces (port `RiskStateStore`): `async def context(self, *, equity: Decimal, day: date, open_symbols: frozenset[str]) -> RiskContext` (lần đầu trong ngày ghi `risk_days.start_equity = equity`, `ON CONFLICT DO NOTHING`); `async def halt(self, *, by: str, now) -> HaltState` (đã halted thì trả `halt_id` cũ); `async def release(self, *, now) -> None`; `async def is_halted(self) -> bool`.
- Produces (port `SnapshotStore`): `async def save(self, snapshot: AccountSnapshot) -> None`; `async def latest(self) -> AccountSnapshot | None`.
- Produces (`application/kill_switch.py`): `class ActivateKillSwitch` (`risk_state`, `starter: KillSwitchStarter`): ghi halt **rồi** khởi động workflow `trading.kill-switch.<halt_id>`; starter lỗi → raise `KillSwitchNotStarted` (đã halted). `class KillSwitchStarter(Protocol): async def start(self, halt_id: uuid.UUID) -> str` (hiện thực Temporal ở Task 8; workflow ID trùng → coi như đã chạy, trả ID). `class ReleaseKillSwitch` (*Khánh chốt 22/12/2026*): chỉ mở khoá khi **cả ba** đúng, trong một giao dịch có khoá dòng `halt_state` (`FOR UPDATE`): (1) có snapshot với `taken_at > halted_at` (nghiêm ngặt), nếu không `NoSnapshotAfterHalt` (`no_snapshot_after_halt`); (2) snapshot đó không còn vị thế, nếu không `PositionsStillOpen` (`positions_still_open`); (3) journal không có lệnh `placing/open/unknown`, nếu không `TradesStillLive` (`trades_still_live`). `RiskStateStore.release` làm cả kiểm tra lẫn mở khoá nên halt chen vào giữa không bị mất; `TradeJournal.transition(→placing)` đọc `halted` dưới `FOR SHARE` và ném `TradingHalted` khi đang halted (Task 7 đổi thành `rejected_by_risk`, lý do `halted`).
- Produces: router theo "Hợp đồng API"; `channel` của kill switch lấy từ `sub` của token (`user:*` → `hub`, `client:telegram-bot` → `telegram`), như quyết định #10 của P3.

- [x] **Bước 1: Test:**

```python
def test_transition_table_rejects_closed_to_open() -> None: ...
async def test_second_live_trade_on_same_symbol_is_rejected_position_open(db) -> None: ...
async def test_concurrent_signals_on_same_symbol_leave_one_live_trade(
    db,
) -> None: ...  # 20 vòng gather(open_signal×2) → đúng 1 awaiting_approval
async def test_same_signal_twice_returns_same_trade_id(db) -> None: ...
async def test_transition_writes_event_in_same_transaction(db) -> None: ...
async def test_day_start_equity_recorded_once_per_business_day(db) -> None: ...
async def test_numeric_columns_round_trip_decimal_exactly(db) -> None: ...
async def test_trades_api_lists_newest_first_with_cursor(api) -> None: ...
async def test_trades_api_requires_trading_read(api) -> None: ...  # 403
async def test_account_api_without_snapshot_returns_empty_positions(api) -> None: ...
async def test_kill_switch_sets_halted_even_when_temporal_is_down(
    api,
) -> None: ...  # starter ném → 503 kill-switch-not-started, is_halted() True
async def test_kill_switch_twice_reuses_halt_id_and_workflow(api) -> None: ...
async def test_kill_switch_requires_trading_kill(api) -> None: ...
async def test_release_refused_while_positions_open(api) -> None: ...
async def test_release_clears_halt(api) -> None: ...
```
- [x] **Bước 2: Code.** Migration lên/xuống chạy được (`test_migrations_up_and_down` mở rộng).
- [x] **Bước 3: Commit** `feat(trading): trade journal, risk state and kill switch API`.

**Tiêu chí xong:** integration xanh trên Postgres thật; `make test s=trading` coverage ≥ 70% gói, ≥ 85% `domain/`.

---

### Task 7: `TradeWorkflow`: duyệt → kiểm lại → đặt lệnh → đối soát

**Model:** Opus. **Mục tiêu:** phần nguy hiểm nhất của phase: không bao giờ gửi lại lệnh, không bao giờ để vị thế thiếu SL, theo đúng vòng đời ở quyết định #12.

**Files:**
- Create: `src/trading/application/trade.py` (use case gọi từ activity: `PrepareTrade`, `RecheckAndSize`, `PlaceEntry`, `ReconcileEntry`, `VerifyStopLoss`, `RecordOutcome`), `src/trading/adapters/temporal/{workflows.py,activities.py}` (phần trade), `tests/workflow/{conftest.py,test_trade_workflow.py,test_trade_end_to_end.py}`, `tests/support/trade_fakes.py`, `tests/unit/test_trade_use_cases.py`
- Modify: `.claude/skills/temporal-testing/SKILL.md` (mục "activity không retry và đối soát")

**Interfaces:**
- Consumes: `request_approval(ApprovalSpec) -> ApprovalOutcome`, `ApprovalActivities` (P3); `evaluate_risk`, `recheck_before_order` (Task 3); 3 port Exchange (Task 5); `TradeJournal`, `RiskStateStore` (Task 6).
- Produces: `@dataclass(...) class TradeInput: signal: SignalDTO` (mọi số là `str`); `@dataclass(...) class TradeResult: trade_id: str; status: str; reason: str | None`; `@dataclass(...) class Prepared: trade_id: str | None; plan: OrderPlanDTO | None; rejected: str | None` (`RejectReason`); `@dataclass(...) class PlaceResult: status: Literal["placed", "rejected"]; exchange_order_id: str | None; reason: str | None`. `SignalDTO`, `OrderPlanDTO` là bản chuỗi của `Signal`, `OrderPlan`, có `to_domain()`/`from_domain()`. `TradeWorkflow.run(self, input: TradeInput) -> TradeResult`, task queue `trading`.
- Produces (activities, class `TradeActivities`, mỗi cái gọi đúng một use case):

| Activity | Retry | Timeout | Việc |
|---|---|---|---|
| `prepare_trade(signal) -> Prepared` | `HTTP_CALL` | 30 s | đọc equity, vị thế, instrument; `RiskStateStore.context`; `evaluate_risk`; ghi `open_signal` hoặc `record_rejection`. Trả `{trade_id, plan | rejected}` |
| `recheck_and_size(trade_id) -> Prepared` | `HTTP_CALL` | 30 s | `is_halted`, giá mới, `recheck_before_order`, `evaluate_risk` lần 2 với số mới; lỗi → `cancelled_stale`/`rejected_by_risk` |
| `set_leverage(symbol, leverage)` | `HTTP_CALL` | 15 s | idempotent |
| `place_entry(trade_id) -> PlaceResult` | **`NO_RETRY`** | 15 s | chuyển `placing` **trước** khi gửi; `client_order_id = trade_id.hex` (32 ký tự); `ExchangeRejected` → `failed`, trả `rejected` (không ném); `OrderOutcomeUnknown` → **ném** |
| `reconcile_entry(trade_id) -> PlaceResult` | `HTTP_CALL` | 15 s | `find_order(client_order_id)`; `None` → ném `OrderNotFoundYet` (retryable) |
| `verify_stop_loss(trade_id) -> bool` | `HTTP_CALL` | 15 s | vị thế có `stop_loss` khớp kế hoạch |
| `emergency_close(trade_id)` | **`NO_RETRY`** + đối soát như `place_entry` | 15 s | đóng bằng `close-position` (`autoCxl=true`), `client_order_id = "x" + hex[:31]` |
| `mark_open / mark_unknown / mark_declined(trade_id, ...)` | `DB_WRITE` | 30 s | `transition` |
| `send_notification` | P3 | P3 | báo kết quả, báo động |

- Luồng `run` (thứ tự là hợp đồng, đổi sau này phải `workflow.patched`):
  1. `prepare_trade` → bị chặn → notify ngắn, trả `rejected_by_risk`.
  2. `request_approval(ApprovalSpec(kind="trading.entry", title=<quyết định #13>, details={trade_id, symbol, side, strategy, entry, stop_loss, take_profit, qty, risk}, ttl=approval_ttl))`. Không `APPROVED` → `mark_declined`, trả `declined`.
  3. `recheck_and_size` → bị chặn → trả `cancelled_stale` hoặc `rejected_by_risk`.
  4. `set_leverage` → `place_entry`.
  5. `place_entry` ném (bất kỳ `ActivityError`, kể cả timeout của Temporal) → `reconcile_entry` với `schedule_to_close_timeout=2 phút` → tìm thấy: đi tiếp như đã đặt; hết thời gian vẫn không thấy → `mark_unknown` + notify `severity=critical` "Kiểm tra tay lệnh <client_order_id>", trả `unknown`. **Không có đường quay lại bước 4.**
  6. `rejected` từ sàn → trả `failed` (+ notify).
  7. `verify_stop_loss` false → `emergency_close` + notify `critical`, trả `unknown` (để người xem); true → `mark_open`, notify "Đã vào lệnh", trả `open`. Đóng lệnh do `SyncWorkflow` (Task 8) ghi.

- [x] **Bước 1: Test workflow** (time-skipping; activity giả cùng tên ở `trade_fakes.py`; approval giả như P3):

```python
async def test_rejected_by_risk_never_asks_for_approval(env) -> None: ...
async def test_declined_approval_places_no_order(env) -> None: ...
async def test_expired_approval_places_no_order(env) -> None: ...  # tua 10 phút
async def test_approved_signal_places_one_entry_with_stop_loss(env) -> None: ...
async def test_stale_price_after_approval_cancels_without_order(env) -> None: ...  # Review Focus 2
async def test_kill_switch_during_approval_blocks_the_order(env) -> None: ...  # Review Focus 4
async def test_place_timeout_reconciles_and_continues_when_order_exists(
    env,
) -> None: ...  # Review Focus 1
async def test_place_timeout_never_sends_a_second_order(
    env,
) -> None: ...  # đếm lần gọi place_entry == 1 trong mọi nhánh
async def test_order_not_found_after_reconcile_budget_marks_unknown_and_alerts(env) -> None: ...
async def test_exchange_rejection_marks_failed_without_reconcile(env) -> None: ...
async def test_missing_stop_loss_closes_position_immediately(env) -> None: ...
async def test_worker_restart_between_place_and_verify_does_not_replace(
    env,
) -> None: ...  # dừng worker sau place, chạy worker mới
```
- [x] **Bước 2: Test đầu-cuối với FakeExchange** (`test_trade_end_to_end.py`, §9 P4): activity **thật** (use case + `FakeExchange` + Postgres thật qua `migrated_service_database`), approval giả trả `APPROVED`: signal → `open` → `FakeExchange` có vị thế với SL → journal có đủ event `signal, risk, approval, recheck, order, stop_loss_verified`. Thêm biến thể `fail_next_place(OrderOutcomeUnknown, after_accept=True)` → vẫn đúng một lệnh trên Fake.
- [x] **Bước 3: Code** use case → activities → workflow. `# WATCH:` ở bước 5 và 7.
- [x] **Bước 4:** cập nhật skill `temporal-testing` (activity `NO_RETRY`, cách giả timeout của activity, đếm lần gọi).
- [x] **Bước 5: Commit** `feat(trading): trade workflow with approval, recheck and reconcile-not-resend`. Gọi `verifier`.

**Tiêu chí xong:** mọi test workflow xanh; test "không gửi lại" chạy qua mọi nhánh lỗi.

---

### Task 8: Scan, sync, `KillSwitchWorkflow`, worker, CLI

**Model:** Sonnet; Opus review bước 1 (kill switch). **Mục tiêu:** vòng lặp chạy một mình theo lịch; kill switch đóng hết; nhật ký tự cập nhật khi SL/TP khớp trên sàn.

**Files:**
- Create: `src/trading/application/{scan,sync,kill_switch}.py` (phần worker), `src/trading/adapters/temporal/{schedules.py,starter.py}`, `src/trading/worker.py`, `tests/workflow/{test_scan,test_sync,test_kill_switch,test_schedules}.py`, `tests/unit/test_trading_cli.py`
- Modify: `adapters/temporal/{workflows,activities,cli}.py`, `bootstrap.py` (`build_worker_dependencies(settings, database, service_client, credentials)`, `TemporalKillSwitchStarter` cho API), compose (`trading-worker`: cùng image, `command: ["python", "-m", "trading.worker"]`, profile `trading`, `mem_limit: 160m`, `secrets: [okx_api_key, okx_api_secret, okx_api_passphrase]`, `HUB_SERVICE_CLIENT_*` với id `trading-worker`; API `trading` có `HUB_TEMPORAL_*`), `Makefile` (`seed-service-clients` thêm `trading-worker`, `trading-signal`, `trading-inspect`, `trading-scan`), `.env.example`, `services/trading/CLAUDE.md`

**Interfaces:**
- Produces: `ScanWorkflow.run(self) -> ScanResult{signals: int, started: list[str]}`: activity `scan_market()` (`HTTP_CALL`, 60 s) chạy mọi `symbol × STRATEGIES` trên `closed_candles(limit=max(required_candles))`, trả `list[SignalDTO]`; với mỗi tín hiệu `workflow.start_child_workflow(TradeWorkflow.run, ..., id="trading.trade.<SYMBOL>.<strategy>.<epoch>", parent_close_policy=ParentClosePolicy.ABANDON)`; `WorkflowAlreadyStartedError` → bỏ qua (chạy bù).
- Produces: `SyncWorkflow.run(self) -> SyncResult{closed: int}`: activity `sync_account()` (`HTTP_CALL`, 60 s): lưu snapshot (equity, vị thế); với mỗi trade `open` mà sàn không còn vị thế → `closed_pnl(since=opened_at)` khớp theo `exchange_order_id`, `transition(closed, realized_pnl, fees, closed_at)` + notify "Đã đóng lệnh … PnL …"; trade `unknown` chỉ được báo lại, không tự sửa.
- Produces: `KillSwitchWorkflow.run(self, halt_id: str) -> KillSwitchResult{cancelled: int, closed: list[str], clean: bool}`: `cancel_all` (`HTTP_CALL`) → `positions` → mỗi vị thế `close_position` (`NO_RETRY`, `client_order_id = "k" + halt_id.hex[:16] + symbol`, lỗi → đối soát như Task 7) → lặp kiểm tra tối đa 3 lần cách 5 s → `clean`; notify kết quả (`critical` nếu chưa sạch). Risk gate tự chặn vì `halted`.
- Produces (`schedules.py`): `ensure_trading_schedules(client, settings)`: `trading.scan` = `ScheduleIntervalSpec(every=15 phút, offset=10 s)`, `overlap=SKIP`, `catchup_window=5 phút` (tín hiệu cũ hơn vô nghĩa); `trading.sync` = mỗi 60 s, `overlap=SKIP`, `catchup_window=1 phút`. Worker gọi lúc khởi động.
- Produces (CLI `python -m trading.adapters.temporal.cli`): `force-signal --symbol --side [--stop-pct 0.01]` (tín hiệu `strategy="manual"` từ giá hiện tại, SL `stop-pct`, TP 2R; **vẫn qua risk gate và duyệt**; in workflow ID); `scan-now`; `inspect` (JSON số dư, vị thế, lệnh mở; không key); `record-fixtures` (Task 5); `download-candles`, `backtest` (Task 4).

- [x] **Bước 1: Test:**

```python
async def test_scan_starts_one_trade_workflow_per_signal(env) -> None: ...
async def test_scan_twice_for_same_candle_starts_no_duplicate(env) -> None: ...
async def test_scan_uses_only_closed_candles(env) -> None: ...
async def test_sync_closes_trade_when_exchange_position_is_gone(
    env,
) -> None: ...  # PnL từ closed_pnl
async def test_sync_leaves_unknown_trades_for_a_human(env) -> None: ...
async def test_kill_switch_cancels_orders_and_closes_every_position(env) -> None: ...
async def test_kill_switch_close_timeout_reconciles_not_resends(env) -> None: ...
async def test_kill_switch_reports_not_clean_after_three_checks(env) -> None: ...
async def test_schedules_are_15m_offset_10s_and_60s_skip_overlap(
    local_env,
) -> None: ...  # start_local như P3
def test_force_signal_builds_two_r_target_from_stop_pct() -> None: ...
```
- [x] **Bước 2: Code**, compose, Makefile. `make seed-service-clients` tạo `trading-worker` (`HUB_SERVICE_SECRET_TRADING_WORKER` sinh bởi `make setup`) và thêm `trading:kill` cho `telegram-bot`.
- [ ] **Bước 3: Chạy thật (OKX Demo):** (chờ key sàn của Khánh) `make up profile="web learning engine trading"`; Temporal UI có 2 Schedule; `make trading-signal symbol=BTC-USDT-SWAP side=buy` → approval hiện ở Hub → duyệt → lệnh có SL trên OKX Demo (`make trading-inspect`) → `POST /api/trading/v1/kill-switch` → vị thế đóng → sync ghi `closed`. Dán workflow ID và trích nhật ký vào `progress.md`. **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [x] **Bước 4: Commit** `feat(trading): scan and sync schedules, kill switch workflow and worker`. Gọi `verifier`.

**Tiêu chí xong:** vòng thật ở bước 3 chạy được; scan chạy ≥ 4 nến liên tiếp không lỗi (log worker).

---

### Task 8b: Quay lại Bybit testnet (thay adapter OKX)

**Model:** Sonnet (Opus review). **Cần trước:** Task 8; key testnet trong `var/secrets/bybit_api_key`, `var/secrets/bybit_api_secret` (chỉ kiểm tồn tại). **Mục tiêu:** spec v1.9 — Khánh có key Bybit testnet (22/12/2026). Thay toàn bộ adapter OKX bằng adapter Bybit v5 chạy chung contract test; port, domain, Task 6–8 không đổi.

**Files:**
- Create: `src/trading/adapters/bybit/{signing,client,exchange,errors,history}.py`, `tests/fixtures/bybit/*.json` (ghi thật), test tương ứng.
- Delete: `src/trading/adapters/okx/`, `tests/fixtures/okx/`, test OKX.
- Modify: `settings.py` (`bybit_environment: Literal["testnet"]`, `bybit_base_url="https://api-testnet.bybit.com"`, `history_base_url="https://api.bybit.com"` (public mainnet kline, không key), `recv_window_ms=5000`, `symbols=("BTCUSDT","ETHUSDT")`, `taker_fee=Decimal("0.00055")`), `secrets.py` (`BybitCredentials`: `api_key`, `api_secret` từ `bybit_api_key`, `bybit_api_secret`; giữ `hide_input_in_errors=True`), compose (2 secret), `.env.example`, `cli.py` (`record-fixtures`, `download-candles`), Makefile, fixture nến + golden (tải lại `BTCUSDT`, sinh lại golden), test chặn host (`*.bybit.com`), runbook `docs/runbooks/trading-testnet.md` (thay runbook OKX), ADR-013 (ghi lịch sử Bybit → OKX → Bybit), notes, learn.

**Interfaces** (port giữ nguyên; `close_position(symbol, client_order_id)` đóng **toàn bộ** vị thế của cặp):
- Produces (lỗi, `domain/errors.py`): `ExchangeUnavailable(TradingError)` (mạng, 5xx, `retCode` 10006 rate limit, 10016 lỗi hệ thống: **thử lại được**); `ExchangeRejected(TradingError)` (`retCode` nghiệp vụ, kèm `code`, `message`: **không** thử lại); `ExchangeAuthFailed(TradingError)` (10003, 10004, 10005: không thử lại, báo động); `OrderOutcomeUnknown(TradingError)` — **chỉ** `place_entry`/`close_position` ném: timeout đọc, đứt kết nối sau khi gửi, 5xx, `ExchangeUnavailable` khi đã gửi request. `# WATCH:` lỗi kết nối **trước** khi gửi (`httpx.ConnectError`) vẫn là `OrderOutcomeUnknown` — không đoán, cứ tra.
- Produces (`signing.py`): `def sign(*, secret: SecretStr, timestamp_ms: int, api_key: str, recv_window_ms: int, payload: str) -> str` (HMAC-SHA256 hex của `timestamp + api_key + recv_window + payload`; `payload` = query string GET hoặc thân JSON POST **đúng chuỗi được gửi**).
- Produces (`client.py`): `class BybitClient` (một `httpx.AsyncClient`, `timeout=request_timeout_seconds`): `get(path, params, *, private: bool)`, `post(path, body)`; HTTP 200 với `retCode != 0` được map như trên. Không bao giờ đưa header ký vào exception hay log.
- Produces (`exchange.py`): `class BybitExchange` hiện thực cả 3 port, endpoint v5: `market/kline`, `market/tickers`, `market/instruments-info`, `position/set-leverage` (110043 = đã đúng → ok), `order/create` (`category=linear`, `orderType=Market`, `positionIdx=0`, `tpslMode=Full`, `slTriggerBy=MarkPrice`, `tpTriggerBy=MarkPrice`), `order/realtime` + `order/history` theo `orderLinkId`, `order/cancel-all` (`settleCoin=USDT`), `position/list` (`settleCoin=USDT`), `account/wallet-balance` (`accountType=UNIFIED`), `position/closed-pnl`.
- Produces (`secrets.py`): `class BybitCredentials(BaseSettings)` (`secrets_dir="/run/secrets"`, `api_key: SecretStr`, `api_secret: SecretStr`, đọc từ file `bybit_api_key`, `bybit_api_secret`); `repr` không lộ giá trị.
- `close_position`: `order/create` market, `reduceOnly=true`, side ngược vị thế, `qty` = size vị thế đọc từ `position/list` ngay trước khi gửi (hoặc `qty="0"` + `reduceOnly` nếu tài liệu v5 xác nhận đóng hết cho tài khoản UTA — đối chiếu tài liệu chính thức, ghi Ruling). Cặp không có vị thế → không gửi, trả kết quả "không có gì để đóng" (không bao giờ gửi lệnh có thể mở vị thế).
- `cancel_all`: `order/cancel-all` (`category=linear`, `settleCoin=USDT`); TP/SL `tpslMode=Full` gắn theo vị thế nên mất khi vị thế đóng. Giữ hợp đồng: huỷ hết hoặc ném lỗi.
- `orderLinkId` ≤ 36 ký tự, chữ/số/`-`/`_`: dùng nguyên các id ≤ 32 chữ/số đã có (quyết định #14).
- Đơn vị: Bybit linear tính `qty` bằng coin (`lotSizeFilter.qtyStep`, `minOrderQty`; `priceFilter.tickSize`; `leverageFilter.maxLeverage`) — không đổi contract.

- [ ] **Bước 1: Ghi dữ liệu thật** bằng `record-fixtures` trên testnet (lệnh nhỏ nhất BTCUSDT có SL/TP, tra theo `orderLinkId`, huỷ hết, đóng, closed-pnl, một lỗi `retCode` thật); tự xoá `userId`, header, từ chối ghi nếu có key/secret; `test_fixtures_contain_no_secrets` quét `X-BAPI-`, `apiKey`, chuỗi hex 64 ký tự. **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
  - Chưa làm phần private (public đã ghi thật): chờ key Bybit testnet hợp lệ của Khánh (10003 API key is invalid).
- [x] **Bước 2: Test (xem FAIL)**: chữ ký khớp ví dụ tài liệu v5; POST ký đúng byte gửi; map `retCode` (10006 rate limit, 10016 → Unavailable; 10003/10004/10005 → AuthFailed; nghiệp vụ → Rejected); contract test chung `FakeExchange`/`BybitExchange`; `close_position` trên cặp không có vị thế không gửi lệnh; lỗi kết nối khi đặt lệnh → `OrderOutcomeUnknown`.
  - Có RED: `test_bybit_errors.py`, `test_bybit_exchange.py`. **Không có RED**: test history, recorder và contract được viết sau code.
- [x] **Bước 3: Code**, xoá OKX; `grep -ri okx services/trading` rỗng (trừ ADR/notes lịch sử).
- [ ] **Bước 4: Chạy thật:** `make trading-inspect` trên testnet (số dư, vị thế), rồi Bước 3 của Task 8 (Schedule chạy, một vòng tín hiệu → duyệt → lệnh có SL → kill switch đóng hết). **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
  - Chưa làm: chờ key Bybit testnet hợp lệ của Khánh (10003 API key is invalid).
- [x] **Bước 5: Commit** `refactor(trading): back to Bybit testnet adapter (spec v1.9)`. Gọi `verifier`.
  - Verifier do controller chạy tại `74dd54f`: `make check` PASS (1387 passed, mypy 416 files, import contracts 11 kept, coverage gate passed).

**Tiêu chí xong:** `make check` xanh; fixture `bybit/` toàn bộ ghi thật; một vòng thật trên testnet ghi vào `progress.md`.

---

### Task 9: FE module `trading` và Telegram `/kill`

**Model:** Sonnet (dùng `frontend-design` cho bố cục, theo style shell). **Mục tiêu:** xem nhật ký và tài khoản trên Hub; bật kill switch từ Hub và Telegram.

**Files:**
- Create: `web/src/modules/trading/{index.ts,api.ts,JournalPage.tsx,AccountPage.tsx,KillSwitchPanel.tsx}`, `web/tests/trading/{JournalPage,AccountPage,KillSwitchPanel}.test.tsx`; `services/telegram_bot/src/telegram_bot/{domain/kill.py,application/kill.py,adapters/trading_api.py}`, test unit/integration tương ứng
- Modify: `web/src/modules` registry của FE, `telegram_bot/adapters/telegram/bot.py` (lệnh `/kill`, callback `kill:`), `telegram_bot/settings.py` (`trading_url: str = "http://trading:8000"`), `bootstrap.py` của bot, compose (bot `HUB_SERVICE_CLIENT_SCOPES` thêm `trading:kill`)

**Interfaces:**
- Consumes: API trading ở "Hợp đồng API".
- Produces (FE): `useTrades(filters)`, `useTrade(id)`, `useAccount()` (`refetchInterval: 30_000`, dừng khi tab ẩn), `useKillSwitch()`, `useReleaseKillSwitch()`. Số hiển thị từ chuỗi, không `parseFloat` để tính toán (chỉ format).
- `JournalPage`: bảng lệnh (thời gian, cặp, chiều, chiến lược, trạng thái, entry/SL/TP, PnL), lọc theo trạng thái; bấm dòng mở chi tiết với `events`. Trạng thái `unknown` nổi bật đỏ.
- `AccountPage`: equity, vị thế (có cột SL; vị thế thiếu SL hiện cảnh báo), thẻ risk (đã lỗ hôm nay / giới hạn, lệnh hôm nay / 5, halted). `KillSwitchPanel`: nút đỏ → hộp xác nhận → gọi API; 503 → hiện "Đã chặn lệnh mới, đóng vị thế chưa bắt đầu — bấm lại"; khi halted: nút "Bật lại giao dịch" (409 `positions-still-open` hiện lý do).
- Produces (bot): `/kill` từ chủ → tin nhắn nút xác nhận; nonce 60 s trong bộ nhớ; bấm → `TradingApi.activate_kill_switch()`; `chat_id` lạ → im lặng (như P3); nonce cũ hoặc lạ → "Hết hạn, gõ /kill lại".

- [x] **Bước 1: Test** (dán dòng FAIL trước khi code):

```ts
it("shows unknown trades in red at the top of the journal")
it("opens trade events on row click")
it("warns when a position has no stop loss")
it("asks for confirmation before activating the kill switch")
it("explains a 503 from the kill switch and keeps the button enabled")
it("shows release only when halted and explains 409")
```
```python
async def test_kill_command_from_owner_asks_for_confirmation() -> None: ...
async def test_kill_confirmation_calls_trading_with_service_token() -> None: ...
async def test_expired_kill_nonce_does_not_call_trading() -> None: ...
async def test_kill_from_foreign_chat_is_ignored() -> None: ...
```
- [x] **Bước 2: Code.**
- [ ] **Bước 3: Chạy thật:** `make web-check`; Hub hiện nhật ký của Task 8; `/kill` từ Telegram thật bật kill switch (OKX Demo), Hub hiện halted; bật lại từ Hub. **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
  - Đã làm (23/12): `make web-check`; Hub hiện trang nhật ký (rỗng) và tài khoản; bật kill switch từ Hub → halted; bật lại → 409 đúng lý do. **Chờ key Bybit testnet hợp lệ / bot token mới của Khánh:** `/kill` Telegram thật; bật lại từ Hub sau khi đóng hết.
- [x] **Bước 4: Commit** `feat: trading journal and account in the Hub, kill switch from Telegram`.

**Tiêu chí xong:** test FE và bot xanh; hai đường kill switch chạy thật.

---

### Task 10: Nghiệm thu OKX Demo: `trading-smoke`, replay, e2e, CI, RAM

**Model:** Sonnet. **Mục tiêu:** tiêu chí §9 P4 được chứng minh bằng lệnh chạy lại được.

**Files:**
- Create: `services/trading/tests/smoke/test_demo_round_trip.py`, `services/trading/tests/workflow/{test_replay.py,histories/*.json}`, `web/e2e/trading.spec.ts`
- Modify: `Makefile` (`trading-smoke via=hub|telegram`), `.github/workflows/ci.yml` (profile `trading` **chỉ** API + migrate, không worker; e2e trading dùng dữ liệu seed), `tools/hub_tools/tests/unit/test_ci_workflow.py`, `docs/learn/harness.md`, ADR-004 (pool `trading`)

**Interfaces:** `make trading-smoke [via=telegram]` = `uv run pytest services/trading/tests/smoke/test_demo_round_trip.py -m smoke` trên stack `web learning engine trading [telegram]` đang chạy. `via=telegram` chờ tối đa 5 phút để Khánh bấm nút trên Telegram; mặc định duyệt qua Hub API bằng token dev user.

- [ ] **Bước 1: Smoke** (OKX Demo thật, không chạy trong CI; code đã viết cho Bybit testnet, chưa chạy xanh: key bị từ chối): **(không làm nữa: thay bằng paper, ADR-019 và P4b)**

```python
async def test_signal_to_journal_round_trip_on_okx_demo(gateway, compose, via) -> None:
    # make trading-signal BTC-USDT-SWAP buy → approval pending → duyệt (hub|telegram)
    # → trade open, `trading-inspect` thấy vị thế có stop_loss
    # → kill switch qua gateway → vị thế đóng, lệnh chờ huỷ → sync: trade closed, có realized_pnl
    # → GET /api/trading/v1/trades/{id} có đủ events
async def test_new_signal_is_blocked_while_halted(gateway) -> None: ...  # rejected_by_risk HALTED; rồi release
async def test_trading_api_keeps_serving_when_worker_and_temporal_are_down(gateway, compose) -> None: ...  # G2
```
- [ ] **Bước 2: Replay** (xong phần test và quét; 6 history ghi từ test env, chờ history thật): thu bằng `make temporal-history` các history thật: `trade_v1_{open,declined,stale}.json`, `kill_switch_v1.json`, `scan_v1.json`, `sync_v1_closed.json`; `test_replay.py` → `replay_directory(...) == 6`. **Quét** mọi history: không chứa key, secret, passphrase, `OK-ACCESS-SIGN` (Review Focus 5). Sửa thử thứ tự activity → replay FAIL (dán dòng lỗi), rồi hoàn lại. **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [x] **Bước 3: E2E:** `trading.spec.ts`: `make e2e-seed-trading` chạy `web/e2e/fixtures/trading.sql` bằng `psql` trong container `postgres` (role `trading_svc`, không cần sàn) → Hub nhật ký hiện → chi tiết → kill switch xác nhận → hiện 503 hoặc halted (CI không có worker: kỳ vọng thông báo 503 đúng chữ).
- [ ] **Bước 4: Chạy thật** (`make smoke`, `make engine-smoke` xanh; `trading-smoke` chờ key testnet và bot token): `make trading-smoke` 3 lần liên tiếp xanh; `make trading-smoke via=telegram` 1 lần (bằng chứng: ảnh hoặc mô tả tin nhắn); `make smoke`, `make engine-smoke` vẫn xanh. **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [ ] **Bước 5: Đo** (đã đo, nhưng `trading-worker` là bản thế thân; đo lại khi có key): `docker stats --no-stream` toàn stack có `trading` và `trading-worker`, `pg_stat_activity`; cập nhật ADR-004, `harness.md`, đầu vào cho đề xuất VPS (§8). **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [x] **Bước 6: CI:** đẩy nhánh, mở PR sau khi Khánh đồng ý push; job ≤ 25 phút. *PR #14, CI xanh 12m11s (run `51241661762`).*
- [x] **Bước 7: Commit** `test: prove P4 acceptance on OKX demo trading`.

**Tiêu chí xong:** smoke OKX Demo xanh 3/3 và 1 lần qua Telegram; replay 6 history xanh trên CI.

---

### Task 11: Review bảo mật và risk, đóng phase

**Model:** Sonnet viết tài liệu; **Opus** qua `reviewer` (điểm dừng §11.7a "cuối P4").

- [x] **Bước 1:** `mkdir -p .claude/tmp && git diff main...HEAD > .claude/tmp/review.diff`; gọi `reviewer` với trọng tâm: 5 mục Review Focus; đường đi của key (secret file → `BybitCredentials` → header) và mọi chỗ có thể in nó; mọi `execute_activity` gọi sàn và `RetryPolicy` của nó; làm tròn qty/SL/TP; bảng chuyển trạng thái; scope của 3 client và dev user; float lọt vào domain.
- [x] **Bước 2:** sửa mọi mục "nên sửa" (test đỏ trước); mục không sửa ghi lý do. Chạy `/code-review high` (điều phối chạy sau đợt sửa).
- [x] **Bước 3:** `/phase-close`: `docs/learn/p4.md` (sơ đồ luồng tín hiệu → lệnh → đóng; kill switch; 5–10 đoạn `file:dòng`; khái niệm mới: `Decimal` context và làm tròn, HMAC, `NO_RETRY` + đối soát, child workflow `ABANDON`, unique index một phần; lỗi thường gặp; thứ tự đọc), `docs/notes/p4/rulings.md`, ADR 013–016 "chấp nhận", spec §6 ghi chú phiên bản đã chốt (hỏi Khánh trước khi sửa spec), `learn/harness.md` mục P4. *(23/12: xong; spec §6 cập nhật sau khi Khánh duyệt.)*
- [x] **Bước 4:** hỏi Khánh trước khi push và trước khi merge PR. *Đã merge PR #14 (`89d2de6`, 23/12/2026); CI trên `main` xanh (run `51243589564`).*

**Tiêu chí xong:** bảng Nghiệm thu P4 tick hết; CI xanh; Khánh đồng ý merge. *Khánh chốt 23/12/2026: merge trước. Sau đó các mục chạy thật trên sàn được thay bằng paper (ADR-019, P4b).*

---

## Nghiệm thu P4 (đối chiếu spec §9, §4.1, §10.6)

> **23/12/2026:** đã merge vào `main` qua PR #14, CI xanh. Khánh quyết định **tạm hoãn** phần chạy thật trên sàn
> (key Bybit testnet bị từ chối, `10003`): không chặn P5. Mục còn để trống bên dưới là các mục đó.
> **Cùng ngày, sau đó:** Khánh bỏ key và lệnh testnet. Các mục đó **được thay bằng ADR-019 và `docs/plan-p4b.md`**, không làm nữa.

- [x] Toàn bộ luồng end-to-end với `FakeExchange` trong test (Task 7 `test_trade_end_to_end.py`).
- [x] Golden test backtest (Task 4).
- [x] Vượt giới hạn bị chặn, mỗi giới hạn một test (Task 3; workflow Task 7).
- [x] Timeout đặt lệnh thì đối soát, không gửi lại (Task 5 phân loại lỗi, Task 7, Task 8 kill switch).
- [ ] Kill switch đóng hết vị thế, chặn lệnh mới tới khi bật lại tay; từ Hub và Telegram (Task 6, 8, 9; thật trên Bybit testnet ở Task 10). *Test xanh; chạy thật chờ key testnet hợp lệ + bot token.* **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [ ] Bybit adapter test bằng dữ liệu ghi sẵn; CI không gọi sàn thật (Task 5, 8b). *Public ghi thật, chặn mạng trong pytest có test; phản hồi private còn viết tay từ tài liệu, chờ key.* **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [x] `FakeExchange` và `BybitExchange` chạy chung contract test (Task 5, 8b).
- [ ] Chạy thật trên Bybit testnet: dữ liệu realtime → tín hiệu → duyệt qua Telegram → lệnh có SL → đóng → nhật ký trên Hub; `make trading-smoke` chạy lại được (Task 10). *Chờ key (10003).* **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [x] Mỗi lệnh có SL trên sàn; thiếu thì đóng ngay (Task 7; final review B1).
- [ ] Key chỉ ở `trading-worker`; không có trong git, log, env, history, fixture (Task 0, 5, 10). *Đã test và quét history môi trường test; quét history thật chờ key.* **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [ ] Replay history thật trong CI (Task 10). *6 history từ môi trường test replay xanh trên CI; history thật chờ key.* **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [ ] ADR 013–016; RAM và connection đo lại (Task 10, 11). *ADR xong (014 viết ở Task 11); RAM worker mới là bản thế thân.* **(không làm nữa: thay bằng paper, ADR-019 và P4b)**
- [x] Review `reviewer` (Opus) đã xử lý; CI xanh; `docs/learn/p4.md` và `docs/notes/p4/` đủ. *CI xanh trên PR #14 và trên `main`.*

## Quyết định đã chốt cho P4

Khi làm task cứ theo bảng này, không hỏi lại. Spec giữ nguyên (ghi chú §6 ở Task 11 sau khi hỏi Khánh).

| # | Quyết định | Vì sao |
|---|---|---|
| 1 | Chỉ báo và backtest: Python thuần trên `Decimal`, backtest tự viết event-driven chạy chính `Strategy` + `evaluate_risk`. Không pandas/polars/thư viện backtest. ADR-014. | Khánh chốt 22/12/2026. Quy tắc `Decimal`; backtest và chạy thật dùng cùng code; golden test không giòn vì float. |
| 2 | Bybit: adapter tự viết trên `httpx` (REST v5), không pybit. ADR-013. | Khánh chốt. pybit sync (`requests`), khó test bằng `respx`, thêm `pycryptodome`. |
| 3 | API key testnet: Docker secret file `var/secrets/bybit_api_{key,secret}` → `/run/secrets`, chỉ `trading-worker`; `SecretStr`; P6 đổi nguồn sang SOPS. ADR-016. | Khánh chốt. Không hiện ở `docker inspect`/env; đường sang SOPS không đổi code. |
| 4 | Cặp `BTCUSDT`, `ETHUSDT` (USDT perpetual, `category=linear`), khung 15 phút, one-way mode (`positionIdx=0`). | Khánh chốt. |
| 5 | Risk: 1% vốn rủi ro mỗi lệnh; lỗ ngày 3% (equity gồm lỗ chưa chốt, so với equity đầu ngày VN) → chặn tới ngày sau; ≤ 5 lệnh/ngày; đòn bẩy ≤ 3x; 1 vị thế mỗi cặp; ký quỹ ≤ 20% vốn mỗi lệnh. | Khánh chốt. |
| 6 | Duyệt TTL 10 phút; trước khi đặt: lệch giá > 0.3% hoặc đã chạm SL → huỷ. Mọi lệnh đều phải duyệt (§4.1). | Khánh chốt. Giải ghi chú của quyết định #9 P3 ("quyết định quá cũ thì không đặt"). |
| 7 | Phí taker 0.055% mỗi chiều, trượt giá backtest 0.02%; vốn backtest 10 000 USDT. | Mức phí VIP 0 của Bybit linear (spec v1.9; Task 8b đặt lại `taker_fee` = 0.00055); trượt giá bảo thủ cho BTC/ETH khung 15m. |
| 8 | `rsi_trend`: RSI(14) Wilder **cắt lên** 30 (trước < 30, nay ≥ 30) và close > EMA(200) → long; **cắt xuống** 70 và close < EMA(200) → short. SL = entry ∓ 1.5 × ATR(14); TP = 2R. | Khánh chốt. |
| 9 | `breakout_retest`: R = max(high) của 20 nến trước nến phá vỡ; phá vỡ = close > R ở một trong 5 nến trước nến hiện tại; nến hiện tại là retest khi low ≤ R × 1.001 và close > R → long; SL = low của nến retest − 1 tick; TP = 2R. Short đối xứng với S = min(low). Một phá vỡ chỉ cho một lệnh (nến retest đầu tiên). | Khánh chốt; cách tính cửa sổ là của Claude để hàm thuần, không giữ trạng thái giữa các nến. |
| 10 | Backtest: vào ở open nến kế tiếp ± trượt giá; SL/TP xét bằng high/low các nến sau; cùng nến chạm cả hai → tính SL; phí cả hai chiều; giới hạn ngày theo ngày VN; còn vị thế ở cuối dữ liệu → đóng ở close cuối. Không mô phỏng duyệt và kiểm lại giá. | Bảo thủ; đơn giản, tính tay được. |
| 11 | Vòng đời: Schedule `trading.scan` (15 phút + 10 s) → child `TradeWorkflow` (`ABANDON`) → kết thúc ở `open`; Schedule `trading.sync` (60 s) ghi `closed`. Không có workflow chạy dài theo dõi vị thế. ADR-015. | Khánh chốt cách A. History ngắn, replay dễ; sync bắt cả vị thế đóng bởi SL/TP, kill switch hay tay. |
| 12 | Chuyển trạng thái hợp lệ: `awaiting_approval → declined | cancelled_stale | rejected_by_risk | placing`; `placing → open | failed | unknown`; `open → closed | unknown`; `unknown → open | closed` (chỉ sync hoặc người). `rejected_by_risk` là dòng mới, không chuyển tiếp. | Một nguồn sự thật cho nhật ký và unique index một phần. |
| 13 | Tiêu đề duyệt (Telegram chỉ hiện tiêu đề): `"{LONG|SHORT} {symbol} {qty} @ {entry} · SL {sl} · TP {tp} · {strategy} · rủi ro {risk} USDT"`; kiểm độ dài với giới hạn `title` của core ở Task 7. | Core gửi Telegram chỉ `title`; người duyệt cần đủ số để quyết. |
| 14 | `orderLinkId` (Bybit: ≤ 36 ký tự, chữ/số/`-`/`_`): lệnh vào = `trade_id.hex` (32); đóng khẩn = `x` + `trade_id.hex[:31]`; kill switch = `k` + số vòng + hex của `halt_id` + symbol (≤ 32, chốt ở Task 8). | Giữ định dạng ≤ 32 chữ/số đã dùng từ Task 7–8 (vừa cả Bybit lẫn OKX); tất định từ DB nên đối soát được sau khi worker chết. |
| 15 | Paper trading (mainnet data, lệnh mô phỏng) **không** làm ở P4. | §9: demo/paper dài ngày là tuỳ chọn chạy nền; spec cấm Fake trong code chạy thật nên paper cần adapter riêng — để khi cần. |
| 16 | Chỉ `trading-worker` có key; API `trading` đọc snapshot từ DB và khởi động workflow; kill switch ghi `halted` trước khi khởi động workflow. | §4.1 "chỉ trading-service đọc được", thu hẹp thêm về worker; kill switch còn tác dụng khi Temporal chết. |
| 17 | RAM: `trading` 128m, `trading-worker` 160m; profile `trading`. CI chỉ bật API + migrate (không worker, không key). | §8; đo lại ở Task 10. |
| 18 | Rule of three DB: rút `env.py` và fixture DB đã migrate ở Task 0. | Quyết định #15 P3. |
| 19 | Mỗi lần push và merge đều hỏi Khánh. | Như P3. |
