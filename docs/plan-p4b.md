# P4b Trading giả lập (paper) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: dùng `superpowers:executing-plans` để làm từng task (không dùng subagent-driven, spec §11.7b). Mỗi task một phiên. Các bước dùng checkbox (`- [ ]`).

> Trạng thái: lập 23/12/2026. Khánh đã chốt hướng và 5 câu ở "Quyết định đã chốt" (23/12/2026). Chưa có code. Khánh mở phiên Task 0 nghĩa là duyệt bản chi tiết này, gồm bảng sửa spec ở Task 0.

**Goal:** Bot trading chạy trọn vòng mà không cần tài khoản sàn: lấy giá thật công khai, Khánh duyệt tín hiệu, hệ thống tự ghi vị thế long/short giả, tự phát hiện chạm SL/TP, và Hub có biểu đồ nến hiện các vị thế đó.

**Architecture:** `PaperExchange` là một adapter mới sau port `Exchange` có sẵn (`application/ports.py`): giá đến từ `MarketDataReader` công khai, còn tiền, lệnh, vị thế nằm trong Postgres schema `trading`. Mọi lần đọc hay ghi tài khoản giả đều **thanh toán SL/TP tới hạn trước**, bằng nến 1 phút đã đóng. Workflow, chiến lược, risk gate, nhật ký, kill switch không đổi. Hub vẽ biểu đồ bằng `lightweight-charts`, dữ liệu lấy qua API `trading`.

**Tech Stack:** FE thêm **đúng một** dependency: `lightweight-charts@5.4.0` (Apache-2.0, kéo theo `fancy-canvas`). Python không thêm gì.

**Spec:** §4.1, §6, §8, §9 (P4), §10.5, §10.6, §12.1.

## Quyết định đã chốt (Khánh, 23/12/2026)

1. **Nguồn giá:** API công khai `https://api.bybit.com/v5/market/*`, không key, không tài khoản, không ký.
2. **Mở lệnh:** bot tìm tín hiệu, Khánh duyệt trên Hub/Telegram rồi mới mở, như hiện nay. Không có nút Long/Short tự mở.
3. **Biểu đồ:** `lightweight-charts`, tự vẽ trên Hub. Không nhúng widget TradingView.
4. **Quét SL/TP:** mỗi 1 phút, dùng Schedule `trading.sync` sẵn có.
5. **Vốn ảo** 10.000 USDT (`HUB_TRADING_STARTING_EQUITY`), BTCUSDT và ETHUSDT, giữ nguyên giới hạn rủi ro.
6. Merge PR #15 (P5) trước khi code. Nghiệm thu P4 trên testnet được **thay** bằng Task 6.

## Global Constraints

- Ràng buộc của `CLAUDE.md` và "Global Constraints" các plan trước vẫn áp dụng.
- **Chỉ gọi `GET /v5/market/*`.** Không có request nào tới Bybit mang key, chữ ký, hay đi vào đường dẫn khác. Không đọc `var/secrets/` và `.env`.
- **Không sửa code workflow và file history.** `make test s=trading` phải replay đủ 6/6 history cũ. Thấy buộc phải sửa thì dừng và hỏi Khánh.
- Tiền, giá, khối lượng là `Decimal` ở Python và chuỗi trong JSON. Chỉ đổi sang `number` ở FE tại đúng chỗ đưa vào biểu đồ, không tính tiền bằng số đó.
- CI và test không gọi mạng thật: dùng dữ liệu ghi sẵn hoặc `bybit-fake`.
- Mọi chỗ người dùng thấy vị thế hay số dư phải ghi rõ **"Giả lập"**.
- Không release kill switch trên DB dev, không `db-reset`. Push, PR, merge: hỏi Khánh trước mỗi lần.
- Nhánh `p4b-paper-trading`, mỗi task một commit, merge một lần cuối bằng merge commit.

## Review Focus

1. **Sót hoặc bịa cú chạm SL/TP:** worker tắt lâu, thiếu nến, nến của phút vào lệnh, nến chưa đóng (Task 3).
2. **Ghi hai lần:** sync, kill switch và TradeWorkflow cùng đụng một vị thế; đóng hai lần làm sai số dư (Task 2, 3).
3. **Mất nguồn giá:** không được bịa giá hay đóng bừa; lỗi phải thành `ExchangeUnavailable` và cuối cùng thành cảnh báo `SyncStale` (Task 1, 3).
4. **API nến** là đường ra ngoài mới của process `trading`: chỉ nhận cặp trong cấu hình, có cache và timeout (Task 4).
5. **Còn sót code gửi lệnh thật** hoặc key trong Compose, settings, tài liệu (Task 4).

## Luật mô phỏng (chốt, mọi task dùng chung)

| Việc | Luật |
|---|---|
| Giá vào | `lastPrice` công khai lúc đặt, cộng trượt giá bất lợi `backtest_slippage` (mua đắt hơn, bán rẻ hơn) |
| Từ chối lệnh vào | Đã có vị thế cùng cặp; giá khớp đã vượt SL hoặc TP; không đủ ký quỹ (`giá × qty / leverage` > tiền khả dụng) → `ExchangeRejected`, không ghi vị thế |
| Nến dùng để quét | Nến 1 phút **đã đóng**, `open_at` ≥ phút kế tiếp sau lúc vào lệnh, theo thứ tự thời gian |
| Chạm SL | Long: `low <= SL`; short: `high >= SL`. Khớp tại SL; nếu `open` của nến đã vượt SL thì khớp tại `open` |
| Chạm TP | Long: `high >= TP`; short: `low <= TP`. Khớp tại TP, kể cả khi giá nhảy qua (bi quan) |
| Chạm cả hai trong một nến | Tính SL, như backtest |
| Giờ đóng | `open_at` của nến + 1 phút |
| Đóng tay, kill switch | `lastPrice`, trượt giá bất lợi |
| Phí | `taker_fee` trên cả hai chiều, trừ một lần lúc đóng: `pnl = chiều × (ra − vào) × qty − (vào + ra) × qty × fee`. `cash` chỉ đổi lúc đóng |
| Equity | `equity = cash + lãi lỗ tạm tính theo lastPrice`; `available = cash − ký quỹ đang giữ` |
| Funding, thanh lý, khớp một phần | Không mô phỏng, ghi rõ trong ADR |

**Giới hạn chấp nhận:** phần còn lại của phút vào lệnh không được xét, và phát hiện chậm tối đa khoảng 2 phút (nến đóng + nhịp sync).

## Quy trình mở và đóng mỗi task

Theo `CLAUDE.md`. Ghi `docs/notes/p4b/task-NN-<tên>.md`, `docs/notes/p4b/rulings.md`, `docs/learn/p4b.md`. Gọi `verifier` cuối Task 2, 3, 4, 6. Lệnh kiểm tra độc lập thì chạy song song.

---

### Task 0: Spec, ADR, thử nguồn giá

- [x] **Bước 1: Nhánh.** PR #15 đã merge chưa (`gh pr view 15`)? Chưa thì dừng và hỏi. Rồi `git fetch origin && git switch p4b-paper-trading && git merge origin/main`.
- [x] **Bước 2: Thử nguồn giá thật** (chỉ đọc, không key) bằng `curl -s --max-time 10`, `category=linear&symbol=BTCUSDT`: `/v5/market/tickers`, `/v5/market/kline?interval=1&limit=5`, `/v5/market/instruments-info`. Cần `retCode` 0. Bị chặn vùng (403) hoặc lỗi: **dừng và hỏi Khánh**, không tự đổi sang sàn khác.
- [x] **Bước 3: Sửa spec** lên v1.10, đúng các chỗ sau, không hơn:

| Chỗ | Sửa thành |
|---|---|
| Dòng trạng thái đầu file, §14 | Thêm v1.10: trading chuyển sang **paper trên giá công khai**; bỏ API key và đặt lệnh testnet (Khánh, 23/12/2026) |
| §4 bảng service | `paper/testnet` → `paper` |
| §4.1 "Phạm vi" | Luồng: dữ liệu thị trường thật (công khai) → chiến lược → risk gate → duyệt → **mở vị thế giả lập** → quét SL/TP → nhật ký. Code chạy thật dùng `PaperExchange`; `FakeExchange` chỉ ở test |
| §4.1 "Định nghĩa môi trường" | Bỏ dòng Testnet. Paper: lệnh mô phỏng nội bộ, SL/TP xét bằng nến 1 phút |
| §4.1 "An toàn" | SL là một phần của vị thế giả lập, worker tắt rồi bật lại vẫn xét đủ các nến đã qua. Câu "đặt sẵn trên sàn" và câu API key: ghi "áp dụng khi có Live" |
| §6 dòng Trading | API công khai Bybit v5, không key; `lightweight-charts` cho biểu đồ |
| §8 bảng Env | dev và staging: `Paper` |
| §9 dòng P4 | "Chạy thật trên testnet" → chạy thật bằng paper trên giá công khai; `make trading-smoke` → `make paper-smoke` |
| §10.5 | `(Bybit testnet, Telegram)` → `(giá công khai Bybit, Telegram)` |
| §10.6 dòng L | `FakeExchange` và `PaperExchange` chung một bộ contract test |

- [x] **Bước 4: ADR-019** `docs/adr/019-paper-trading.md`: bối cảnh (key testnet bị `10003`, mục tiêu là học luồng), quyết định, luật mô phỏng, phần không mô phỏng, đường quay lại Live (viết adapter mới sau cùng port; code Bybit cũ còn trong git tại `89d2de6`). ADR-013 và ADR-016 thêm dòng "được thay một phần bởi ADR-019".
- [x] **Bước 5: Commit** `docs: move trading to paper on public prices`.

### Task 1: Nguồn giá công khai

**Files:** Create `services/trading/src/trading/adapters/bybit/market_data.py`, `tests/unit/test_market_data.py`; Modify `application/ports.py`, `adapters/bybit/{parsing,history}.py`, `domain/market.py`, `settings.py`, `.env.example`, `tests/support/fake_exchange.py`.

**Interfaces (Produces):**
```python
class CandleInterval(StrEnum):  # domain/market.py; giá trị là mã `interval` của Bybit
    M1 = "1"
    M5 = "5"
    M15 = "15"
    H1 = "60"
    H4 = "240"


class CandleReader(Protocol):  # application/ports.py
    async def candles_since(self, symbol: str, *, since: datetime) -> list[Candle]:
        """Every closed 1m candle with open_at >= since, oldest first, without gaps.

        Raises: ExchangeUnavailable: a page failed or a minute is missing; nothing is guessed.
        """

    async def recent_candles(
        self, symbol: str, interval: CandleInterval, *, limit: int
    ) -> list[Candle]:
        """For the chart: newest `limit` candles, oldest first, the forming one included."""


class PublicMarketData:  # implements MarketDataReader and CandleReader
    def __init__(self, http: httpx.AsyncClient, *, now: Callable[[], datetime]) -> None: ...
```

- [x] **Bước 1: Test đỏ** (`respx`, dữ liệu ghi sẵn): thứ tự tăng dần; bỏ nến đang chạy ở `candles_since`, giữ ở `recent_candles`; phân trang quá 1000 nến; **thiếu một phút ở giữa → `ExchangeUnavailable`**; `retCode` khác 0, HTTP 403/429/5xx, timeout, JSON hỏng → `ExchangeUnavailable`; giá đọc bằng `Decimal`; mọi request là `GET /v5/market/` và không có header `X-BAPI-*`.
- [x] **Bước 2: Code.** `last_price` dùng `tickers`; `instrument` cache trong process. `is_closed` và `candle_from_row` nhận độ dài nến thay vì cố định 15 phút; `history.py` và golden test backtest giữ nguyên kết quả.
- [x] **Bước 3: Settings.** `history_base_url` đổi tên thành `market_base_url` (mặc định `https://api.bybit.com`); chưa xoá setting khác (Task 4). `FakeExchange` thêm hai method mới và `seed_minutes()`.
- [x] **Bước 4:** ghi lại fixture nến 1 phút của BTCUSDT và ETHUSDT (30 nến mỗi cặp) từ API công khai vào `tests/fixtures/bybit/`, ghi nguồn và ngày vào `tests/fixtures/README.md`.
- [x] **Bước 5:** `make test s=trading`, `make lint`, `make types`, `make imports`. **Commit** `feat(trading): read public prices and one-minute candles without a key`.

### Task 2: Tài khoản giả và `PaperExchange`

**Files:** Create `migrations/versions/0004_paper_account.py`, `domain/paper.py`, `application/paper.py`, `adapters/db/paper.py`, `tests/unit/test_paper_domain.py`, `tests/integration/test_paper_store.py`; Modify `adapters/db/tables.py`, `application/ports.py`, `tests/contract/conftest.py`, `tests/support/contract_harness.py`.

**Bảng (schema `trading`):**
- `paper_account`: một dòng (`id = 1`), `cash numeric`, `started_at`. Tạo lần đầu bằng `INSERT ... ON CONFLICT DO NOTHING` với `starting_equity`.
- `paper_leverage`: `symbol` PK, `leverage`.
- `paper_orders`: `client_order_id` PK (≤ 32 ký tự), `symbol`, `side`, `kind` (`entry` | `close`), `qty`, `price`, `filled_at`.
- `paper_positions`: `id` uuid PK, `symbol`, `side`, `qty`, `entry_price`, `stop_loss`, `take_profit`, `leverage`, `opened_at`, `checked_until`, `closed_at`, `exit_price`, `exit_reason` (`stop_loss` | `take_profit` | `manual`), `fees`, `pnl`. Unique index một phần: mỗi `symbol` tối đa một dòng có `closed_at IS NULL`. Đóng là cập nhật dòng, **không xoá**.

**Interfaces (Produces):** `domain/paper.py` thuần, không I/O: `PaperPosition`, `PaperExit`, `entry_fill(...)`, `find_exit(position, candles) -> PaperExit | None`, `net_pnl(...)`, `balance(...)`. `application/paper.py`: `PaperExchange` implement `Exchange`, nhận `MarketDataReader & CandleReader`, `PaperStore`, `RiskLimits` (phí, trượt giá), `clock`.

- [x] **Bước 1: Contract test.** Thay tham số `"bybit"` bằng `"paper"` (Postgres thật, giá từ `FakeExchange`), giữ `"fake"`. 13 test cũ phải chạy cho cả hai. `reject_next_order` của paper: làm thiếu ký quỹ, mã `110007`.
- [x] **Bước 2: Test đỏ của store:** hai `place_entry` cùng cặp chạy song song → đúng một thành công; gọi lại cùng `client_order_id` → trả lệnh cũ, không mở thêm; hai lần đóng song song → `cash` chỉ đổi một lần, lần kia `ExchangeRejected(code=NO_POSITION_CODE)`; `closed_pnl(since=...)` lấy cả mốc bằng `since`.
- [x] **Bước 3: Code.** Mỗi thao tác ghi là một transaction, khoá dòng `paper_account` bằng `SELECT ... FOR UPDATE` trước. **Gọi mạng lấy giá trước khi mở transaction**, không giữ khoá trong lúc chờ mạng. Lỗi DB trước khi ghi → `ExchangeUnavailable`; lỗi khi commit → `OrderOutcomeUnknown` (workflow tự tra lại bằng `find_order`). `cancel_all` trả 0 vì lệnh thị trường khớp ngay. Không có vị thế mở thì `positions()` không gọi mạng.
- [x] **Bước 4:** `make check`; `verifier`. **Commit** `feat(trading): keep a paper account behind the Exchange port`.

### Task 3: Quét SL/TP

**Files:** Modify `domain/paper.py`, `application/paper.py`, `adapters/db/paper.py`; Test `tests/unit/test_paper_domain.py`, `tests/integration/test_paper_settlement.py`, `tests/workflow/` (chỉ thêm).

- [x] **Bước 1: Test đỏ của `find_exit`**, parametrize cả long và short: chạm SL; chạm TP; chạm cả hai → SL; nhảy qua SL → `open`; nhảy qua TP → TP; giá đúng bằng mức; chưa chạm → `None`; bỏ nến của phút vào lệnh; lấy nến chạm **đầu tiên**. Thêm property test (hypothesis): kết quả quét một lần bằng kết quả quét chia nhiều đoạn bất kỳ.
- [x] **Bước 2: Test đỏ của `settle_due`:** worker tắt 3 ngày (> 4000 nến) vẫn đóng đúng nến; thiếu nến → `ExchangeUnavailable`, không đổi vị thế và `checked_until`; hai lần settle song song chỉ đóng một lần; một cặp lỗi giá không làm cặp kia bị đóng sai.
- [x] **Bước 3: Code.** `PaperExchange.settle_due()` lấy nến từ `checked_until`, tìm điểm thoát, rồi trong transaction kiểm lại vị thế còn mở mới ghi. `positions`, `equity`, `place_entry`, `close_position` gọi nó trước. `closed_pnl` và `find_order` chỉ đọc DB.
- [x] **Bước 4: Test nối với phần có sẵn** (không sửa `sync.py`): vị thế chạm SL → `SyncAccount` ghi trade `closed` đúng PnL và gửi một thông báo; chạm SL ngay trong lúc TradeWorkflow đang kiểm SL → `unknown`, rồi sync tự ghi `closed`; kill switch bấm khi SL vừa chạm → không đóng hai lần.
- [x] **Bước 5: Đối chiếu backtest:** cùng một chuỗi nến, cùng tín hiệu, `find_exit` và `run_backtest` ra cùng giá thoát và PnL khi không có nhảy giá.
- [x] **Bước 6:** `make check`; `verifier`. **Commit** `feat(trading): close paper positions when a candle touches the stop or the target`.

### Task 4: Nối vào worker, bỏ key, API nến

**Files:** Modify `bootstrap.py`, `worker.py`, `settings.py`, `adapters/temporal/cli.py`, `adapters/http/{account,status}.py`, `deploy/compose/{compose,obs-smoke}.yaml`, `tools/hub_tools/src/hub_tools/obs_stack.py`, `Makefile`, `.env.example`, `.importlinter`, `services/trading/CLAUDE.md`, `tests/smoke/test_observability.py`, `tests/support/{bybit_server,obs_smoke}.py`; Create `adapters/http/candles.py`, `docs/runbooks/trading-paper.md`; Delete `secrets.py`, `adapters/bybit/{client,exchange,signing,recorder}.py`, test và support chỉ phục vụ chúng, `docs/runbooks/trading-testnet.md`.

- [x] **Bước 1: Worker.** `build_worker_dependencies` dùng `PaperExchange`, bỏ tham số `credentials`. `preflight` đọc giá mỗi cặp trong `settings.symbols`. Trước khi xoá file, `grep` nơi dùng: phần còn cần (`check_body`, `parsing`) thì giữ lại.
- [x] **Bước 2: Bỏ khoá sàn.** Xoá `bybit_environment`, `bybit_base_url`, `recv_window_ms`, hai Docker secret, và `make trading-record-fixtures`. `environment` trong API trả `"paper"`. Giữ profile `trading-worker` và `user:` của nó. Không đụng file trong `var/secrets/`; nhắc Khánh tự xoá hai file key.
- [x] **Bước 3: CLI.** `trading-inspect`, `trading-signal`, `trading-scan`, `trading-resolve` chạy trên tài khoản giả.
- [x] **Bước 4: API nến** `GET /v1/candles?symbol=&interval=&limit=`, scope `trading:read`: `symbol` ngoài `settings.symbols` → 422; `interval` theo `CandleInterval`; `limit` 1–1000, mặc định 300; giá là chuỗi; nguồn giá lỗi → 503 problem+json, không lộ URL. Cache trong process 3 giây theo (symbol, interval, limit), các request trùng nhau dùng chung một lần gọi.
- [x] **Bước 5: `obs-smoke`.** `cancel_all` không còn gọi mạng nên **bài cảnh báo cũ (`kill_cancel_all` lỗi) sẽ không lỗi nữa**. Đổi kịch bản: máy giả trả nến 1 phút sinh từ giá đặt được (`POST /__price`) → `trading-signal` → duyệt → có vị thế → `set_exchange("fail")` → kill switch → `kill_scan` lỗi, kèm `request_id`. Thay `order_create_calls() == 0` bằng "mọi request tới máy giả đều nằm dưới `/v5/market/`". Bỏ hai secret Bybit khỏi `obs_stack` và test của nó.
- [x] **Bước 6: Test canh:** không service nào trong Compose còn secret `bybit_*`; `src/trading` không còn `X-BAPI`, `order/create`, `api-testnet`.
- [x] **Bước 7:** `make check`; `make down && make obs-up && make obs-smoke && make obs-down`; `verifier`. **Commit** `feat(trading): run the worker on the paper account and drop the exchange key`.

### Task 5: Trang biểu đồ

**Files:** Create `web/src/modules/trading/{ChartPage.tsx,CandleChart.tsx,chartData.ts}` và test; Modify `index.ts`, `api.ts`, `AccountPage.tsx`, `JournalPage.tsx`, `web/package.json`, `adapters/http/manifest.py`.

- [x] **Bước 1:** đọc skill `frontend-design` và tài liệu `lightweight-charts` v5 (`addSeries(CandlestickSeries)`, `createPriceLine`, `createSeriesMarkers`) trước khi viết, vì API v5 khác v4.
- [x] **Bước 2: Test đỏ** cho `chartData.ts` (thuần): chuỗi → điểm nến; giờ hiện theo giờ VN; đường giá vào, SL, TP của vị thế đang mở; điểm mở và đóng từ nhật ký; bỏ trade không có giá vào. `ChartPage`: đang tải, lỗi 503, chưa có vị thế.
- [x] **Bước 3: Code.** `CandleChart.tsx` là nơi **duy nhất** import thư viện (jsdom không có canvas nên test giả đúng file này); `chart.remove()` khi unmount; không tạo lại biểu đồ mỗi lần có dữ liệu mới. Chọn cặp BTC/ETH và khung 1m, 5m, 15m, 1h, 4h. Tải lại nến mỗi 5 giây, tài khoản mỗi 15 giây, dừng khi tab ẩn. Route tải lười để không làm nặng gói chính.
- [x] **Bước 4: Nhãn.** "Giả lập" trên cả ba trang; long xanh, short đỏ và có chữ, không chỉ dựa vào màu. Lãi lỗ tạm tính lấy từ `/v1/account`, kèm giờ chụp. Bỏ chữ "Bybit testnet". Giữ logo ghi nguồn của TradingView theo yêu cầu của thư viện. Menu "Biểu đồ" đứng đầu.
- [x] **Bước 5:** `make web-check`, `make test s=trading`; mở trang thật với dữ liệu thật, chụp sáng, tối và khổ điện thoại. **Commit** `feat(web): show live candles with the paper positions`.

### Task 6: Chạy thật và đóng phase

- [ ] *(chờ Khánh)* **Bước 1:** xem dữ liệu dev trước: trade còn sống, kill switch, 2 dòng `e2e_seed`. Trade cũ còn `open`/`unknown` mà tài khoản giả không có thì **hỏi Khánh**, không tự sửa DB.
- [ ] *(chờ Khánh)* **Bước 2:** `make up profile="web learning engine telegram trading trading-worker observability"`. Workflow kill switch cũ (`93ce333e`) chạy hết trên tài khoản giả; snapshot sạch thì **nhờ Khánh** bấm "Bật lại giao dịch" trên Hub.
- [ ] *(chờ Khánh)* **Bước 3: Vòng thật với giá thật:** `make trading-signal symbol=BTCUSDT side=buy` → Khánh duyệt trên Telegram → vị thế hiện trên biểu đồ → chờ chạm SL/TP (không chạm trong 2 giờ thì ghi lại, dùng Bước 4 làm bằng chứng cho phần đóng) → nhật ký có PnL. Lặp với `side=sell`. Thử kill switch khi đang có vị thế.
- [x] **Bước 4: `make paper-smoke`** thay `make trading-smoke`: chạy trên stack `personal-hub-obs` với máy giả, đẩy giá qua SL rồi TP, kiểm trade `closed` và PnL đúng tới từng số lẻ. Thêm vào CI sau `make obs-smoke`.
- [x] **Bước 5: e2e:** `web/e2e/trading.spec.ts` thêm bài mở trang biểu đồ (CI không gọi mạng thật: chặn API nến trong Playwright). *Mới qua lint và tsc; chạy lần đầu trên CI.*
- [ ] *(chờ Khánh)* **Bước 6:** worker chạy ít nhất 6 giờ: không có `SyncStale` sai, RAM đo bằng `docker stats` và cập nhật `mem_limit` nếu cần.
- [x] **Bước 7: Review:** `reviewer` trên `main...HEAD` với 5 mục Review Focus, sửa mục nên sửa, `/code-review high`.
- [x] **Bước 8:** đánh dấu các mục "tạm hoãn, trước P8" của `plan-p4.md` là được thay bằng ADR-019; cập nhật `progress.md`, `learn/p4b.md`. Hỏi Khánh trước khi push, và trước khi merge.

## Nghiệm thu P4b

- [x] Không còn key, chữ ký hay đường gửi lệnh nào trong code và Compose (Task 4).
- [x] Tín hiệu → duyệt → mở vị thế giả theo giá công khai mới nhất, cả long lẫn short (Task 6). *Duyệt thật trên Telegram chờ Khánh.*
- [x] SL/TP được phát hiện đúng, kể cả khi worker tắt (Task 3).
- [x] Hub có biểu đồ nến kèm giá vào, SL, TP, điểm mở và đóng (Task 5).
- [x] Mất nguồn giá thì không đóng bừa và có cảnh báo (Task 3, 4).
- [x] Replay 6/6 history cũ xanh, không sửa workflow (mọi task).
- [ ] CI xanh, `make paper-smoke` xanh (Task 6). *`paper-smoke` xanh trên máy; CI chờ Khánh cho push.*

## Prompt cho phiên mới

Mỗi task mở một phiên Claude Code mới ở gốc repo, thay `N`:

```
Đọc CLAUDE.md, docs/progress.md và @docs/plan-p4b.md. Làm Task N của plan này, chỉ Task N, rồi dừng.
- Làm trên nhánh p4b-paper-trading. Chỉ commit trên máy; không push, không mở PR.
- Chỉ gọi API công khai GET /v5/market/*. Không đọc var/secrets và .env. Không release kill switch trên DB dev, không db-reset.
- Không sửa workflow hay file history. Không thêm dependency ngoài plan.
- Dừng và hỏi tôi khi plan mâu thuẫn với spec hoặc code thật, cần quyền hay dependency ngoài plan, hoặc một lỗi sửa 2 lần chưa xong.
- Xong thì chạy lệnh kiểm tra của task, tick checkbox, cập nhật progress.md kèm bằng chứng, rồi báo tôi ngắn gọn.
```
