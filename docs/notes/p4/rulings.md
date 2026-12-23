# P4 · Các quyết định (ruling) và quyết định của Khánh

Gom từ nhật ký điều phối P4 và báo cáo của từng task. Mỗi dòng: **quyết định — vì sao — giá nếu sai**.
Quyết định có ảnh hưởng tiền đánh dấu 💰. Khánh có thể phủ quyết bất kỳ dòng nào.

## Quyết định của Khánh

| Ngày | Quyết định |
|---|---|
| 22/12 | 4 câu hỏi chặn của plan: không thêm thư viện, client sàn tự viết, chiến lược + risk gate theo bảng #5–#9, key là Docker secret; cách A (Schedule 15 phút, mỗi workflow một việc). |
| 22/12 | Chuyển sang OKX Demo (tài khoản Bybit bị chặn vùng): spec v1.8, Task 4b. |
| 22/12 | Làm tiếp Task 5→9 khi chưa có key: fixture public ghi thật, phản hồi private viết tay từ tài liệu, các bước chạy thật để mở. |
| 22/12 | 💰 Size lệnh phải gồm phí + trượt giá trong rủi ro mỗi đơn vị, để 1% là trần lỗ thật. |
| 22/12 | Release kill switch chỉ khi (1) có snapshot sau lúc halt, (2) snapshot đó không còn vị thế, (3) journal không còn lệnh `placing/open/unknown`; không thì 409 nêu điều kiện. |
| 22/12 | Quay lại Bybit testnet (đã có key): spec v1.9, Task 8b thay adapter OKX. |
| 22/12 | 💰 M6: đang halted mà còn vị thế thì sync tự khởi động vòng kill mới (run id mới) + báo critical. |

## Ruling theo task

- Ruling R1 (T0): chặn Read/Edit/Write `./var/secrets/**` và các lệnh đọc Bash (`cat|head|…`) chứ không chặn hết `Bash(*var/secrets*)` — chặn hết thì `test -f` và lệnh compose cũng hỏng — giá nếu sai: một cách đọc khác (vd. `python -c`) không bị luật chặn; CLAUDE.md và review che phần này.
- Ruling R2 (T1): tên icon `chart-candle` giữ nguyên (FE không có bảng icon) — không có dependency npm mới — giá nếu sai: đổi icon cho đẹp.
- Ruling R3 (T1–T4): làm theo plan (Bybit) và nhốt tên riêng của sàn trong settings và `adapters/<sàn>` — đổi sàn chỉ chạm settings và adapter — giá nếu sai: đổi tên nhỏ.
- Ruling (T0): khai `alembic` trong pyproject của `hub_common`, `hub_tools` — đã có trong lock nên không phải dependency mới — giá nếu sai: `telegram-bot` kéo thêm alembic lúc chạy.
- Ruling (T1): `GET /v1/status` có auth làm đích smoke tới Task 6 — giá nếu sai: một route thừa.
- Ruling (T2): SL của `breakout_retest` = đúng low của nến retest; Task 3 `round_stop` làm tròn ra xa entry — chiến lược không biết tick — giá nếu sai: SL chặt hơn một tick.
- Ruling (T2): RSI Wilder tham chiếu = 70.46 (tính tay), số 70.53 của plan sai — giá nếu sai: không (đã kiểm số học).
- 💰 Ruling (T3): settings chặn phân số trong (0, 1], `max_leverage` 1..10 (trần cứng), `max_trades_per_day ≥ 1`, TTL duyệt 30..86400 s — tránh `3` bị hiểu là 300% — giá nếu sai: config trên 10x bị từ chối lúc khởi động.
- 💰 Ruling (T3): chạm đúng 3% lỗ ngày là bị chặn (≥); qty tính từ SL đã làm tròn — giá nếu sai: chặt hơn một đơn vị.
- 💰 Ruling (T3): risk gate lần 2 gọi `evaluate_risk(replace(signal, entry=last_price))` — "số liệu mới" của plan — giá nếu sai: size lệch theo giá cũ.
- 💰 Ruling (T3): các minor an toàn tiền sửa ngay (thứ tự kiểm toàn bộ, lệch đúng bằng ngưỡng là qua, qty ≤ 0 bị từ chối, `INVALID_STOP` cho entry ≤ 0 / SL ≤ 0 / TP sai phía) — giá nếu sai: lỗi TP sai phía báo là `invalid_stop`.
- Ruling (T4): backtest neo entry vào giá khớp mô phỏng trước khi tính size (như lần 2) — giá nếu sai: lệch ≤ trượt giá so với chữ của plan.
- Ruling (T4): `download-candles` ghi thêm `<csv>.instrument.json` để golden test đọc — giá nếu sai: thêm một file fixture.
- Ruling (T4): SL/TP xét từ chính nến khớp; thoát đúng ở SL/TP (không gap); PnL đã trừ phí; giới hạn ngày theo equity đã chốt — giá nếu sai: backtest lạc quan (ghi ở ADR-014).
- Ruling (T4b): phí taker OKX 0.05% chưa kiểm được — giá nếu sai: PnL backtest lệch chút; đã thay bằng 0.055% của Bybit ở Task 8b.
- Ruling (T5): `trading-worker` có profile Compose riêng `trading-worker` — thiếu file key thì `make up profile="web trading"` và CI không hỏng — giá nếu sai: Task 8/10 phải thêm profile vào lệnh up/smoke (đã làm).
- Ruling (T5): worker chạy uid 1000 qua `HUB_TRADING_WORKER_UID` để đọc file secret 0600 — giá nếu sai: worker không đọc được key, lộ ra ở lần chạy thật đầu.
- 💰 Ruling (T6): kill switch bật đúng lúc chuyển `placing` → `rejected_by_risk` lý do `halted` (không thêm trạng thái) — giá nếu sai: thêm trạng thái + migration sau.
- 💰 Ruling (T7): verify không thấy vị thế sau khi khớp → `unknown` + critical, KHÔNG gửi lệnh đóng — trạng thái mơ hồ thì không gửi gì — giá nếu sai: vị thế có thật không được quản lý tới khi người xử lý (vẫn có SL trên sàn).
- 💰 Ruling (T8): không thấy vị thế VÀ đang halted → ghi `open` để sync ghi `closed` (không critical) — kill switch giải thích vị thế mất — giá nếu sai: vị thế mất vì lý do khác lúc halted được ghi từ closed-pnl thay vì báo động; release vẫn cần snapshot sạch.
- 💰 Ruling (T8 vòng 2): đang halted mà thiếu SL vẫn đóng khẩn cấp (reduce-only) — quy tắc "không SL thì đóng" là toàn cục — giá nếu sai: một lệnh đóng thừa vô hại.
- Ruling (T8): id đóng của kill switch dùng `halt_id.hex[:20]` (brief nói 16) — thêm khoảng an toàn, vẫn ≤ 32 — giá nếu sai: không.
- Ruling (T8b): đi tiếp review và Task 9 khi key testnet trả 10003; bước chạy thật để mở — giá nếu sai: lỗi adapter chỉ lộ ở lần chạy thật đầu (contract test từ tài liệu).
- Ruling (T9): chạy thật Task 9 chỉ đường Hub (halt + 409 mong đợi); Telegram thật chờ key + bot token — giá nếu sai: đường bot chỉ được test.
- Ruling (T10): đọc "OKX Demo" của plan là Bybit testnet — spec v1.9 — giá nếu sai: không.
- Ruling (T10): thiếu key thì vẫn làm hết (smoke, replay + quét, e2e, CI, đo); 6 history thu từ môi trường time-skipping với `FakeExchange`, cùng tên file, ghi rõ nguồn — replay kiểm tính tất định của code workflow, đúng cho cả hai — giá nếu sai: replay sót một đường chỉ có ở history thật tới khi thu lại.
- Ruling (T10): không push/PR nháp trong vòng lặp — push cần Khánh đồng ý — giá nếu sai: chậm bằng chứng CI.
- Ruling (T11): bước 1 của Task 11 (reviewer Opus trên `main...HEAD`) chính là review cuối nhánh; một đợt sửa làm cả bước 2 và tài liệu bước 3; `/code-review high` chạy một lần sau đợt sửa — giá nếu sai: không (cùng độ phủ).

## Ruling của đợt sửa cuối (final review)

- 💰 Ruling (S1, controller): qty gửi đi = min(qty lần 2, qty đã duyệt), `approved_qty` đi trong `RecheckRequest`, `risk_amount` tính lại — khớp §4.1 "mọi lệnh đều phải duyệt", chỉ có thể bảo thủ hơn — giá nếu sai: vị thế nhỏ hơn ngân sách 1% khi giá trôi có lợi. Khánh có thể phủ quyết.
- 💰 Ruling (B1): kết quả đóng khẩn cấp có 4 loại; "lệnh đóng chết, filled 0" là vị thế còn và luôn critical, cả khi halted (trade vẫn ghi `open` khi halted để sync M6 khởi động vòng kill) — giá nếu sai: một báo động thừa.
- 💰 Ruling (S2): thử lại tối đa 3 lần (cách 0.5 s) lần đọc vị thế TRƯỚC khi gửi lệnh đóng, trong adapter; không đổi workflow — chưa gửi gì nên thử lại vô hại; cách "lỗi riêng để workflow gọi lại" đổi chuỗi command — giá nếu sai: 3 lần đọc đều lỗi thì vẫn rơi vào tra cứu 2 phút như cũ.
- 💰 Ruling (S3): kill switch bỏ tra cứu khi lỗi đóng là `ExchangeRejected`, `ExchangeAuthFailed` hoặc `ExchangeUnavailable` (adapter đổi mọi lỗi SAU khi gửi thành `OrderOutcomeUnknown`), bọc `workflow.patched("kill-close-skip-reconcile-when-not-sent")` vì một `KillSwitchWorkflow` đang Running ở Temporal dev — giá nếu sai: vòng sau gửi một lệnh đóng reduce-only thừa, vô hại.
- 💰 Ruling (S4): 2xx JSON không có `retCode` → `ExchangeUnavailable` (lệnh thành "không rõ"); 4xx không có `retCode` giữ phân loại cũ — giá nếu sai: một lần đọc lỗi được thử lại.
- 💰 Ruling (S5): sync dọn `awaiting_approval` quá `TTL + 3 × OUTAGE_BUDGET + 15 phút` (mặc định 3 giờ 25 phút) sang `cancelled_stale` (`approval_abandoned`) + cảnh báo `warning` — ngưỡng lâu hơn mọi lúc workflow còn sống (tạo/đọc/hết hạn duyệt mỗi bước chịu outage 1 giờ); dọn nhầm vẫn an toàn vì `placing` từ `cancelled_stale` bị chặn — giá nếu sai: cặp tiền bị khoá tới 3,5 giờ thay vì vĩnh viễn; hoặc một lệnh đã duyệt muộn không được đặt.
- Ruling (S7): smoke dừng (pytest.fail) khi đã halted, không có biến môi trường cho phép tự release — chốt an toàn của người khác không được gỡ tự động — giá nếu sai: phải release tay trước mỗi lần smoke sau một halt.
- Ruling (gợi ý): `SEND_TIMEOUT` 60 s riêng cho `place_entry`, `emergency_close`, `kill_close`; `ORDER_TIMEOUT` 15 s giữ cho verify/leverage/scan — đổi timeout không đổi chuỗi command (replay xanh); ngưỡng mồ côi 15 phút vẫn > 1,5 × pha `placing` (test) — giá nếu sai: chờ lâu hơn trước khi tra cứu.
- Ruling (gợi ý, không sửa): `ExchangeAuthFailed` lúc đặt lệnh vẫn đi đường tra cứu → `unknown` + critical, không chuyển thành `failed` — cách hiện tại bảo thủ, đằng nào người cũng phải sửa key — giá nếu sai: cặp tiền bị giữ ở `unknown` tới khi người xem.
- Ruling (gợi ý): `RecheckAndSize` chạy lại sau khi lần trước đã commit lời từ chối thì trả kết quả theo journal (idempotent) — giá nếu sai: không.

## Ruling của đợt sửa code review (C1–C16)

- 💰 Ruling (C2, controller): sync tự gỡ `unknown` khi sàn có bằng chứng: vị thế cùng chiều có SL → `open`; hết vị thế và closed-pnl phủ đủ qty → `closed`. SL khác kế hoạch vẫn sang `open` nhưng báo `warning` — giá nếu sai: lệnh chạy với SL lệch tới khi người đọc cảnh báo.
- 💰 Ruling (C2): `resolve-trade` chỉ chuyển `unknown`/`open` → `closed`, từ chối khi sàn còn vị thế hoặc lệnh vào còn khớp được; không có bằng chứng thì PnL để trống, không ghi 0. Quy tắc release không đổi — giá nếu sai: nhật ký thiếu PnL của lệnh đó.
- 💰 Ruling (C4, controller): ngày là ngày VN (quyết định #5); equity đầu ngày do lần sync đầu sau 0 giờ ghi, không ghi đè — giá nếu sai: worker tắt lúc 0 giờ thì mốc là lần sync đầu sau đó.
- 💰 Ruling (C8): `cancel_all` tách được theo tài liệu v5 (`orderFilter=Order`, rồi `StopOrder` + `stopOrderType=Stop`), nên SL/TP của vị thế được giữ ở cả lần huỷ đầu và cuối; sàn tự gỡ khi vị thế đóng. Lệnh điều kiện do người tự đặt vẫn bị huỷ — giá nếu sai: SL sót lại sau khi đóng (reduce-only) hoặc bị huỷ như trước; chưa kiểm trên sàn thật.
- 💰 Ruling (C6): id đóng của kill switch giữ định dạng cũ khi symbol là 1–10 chữ HOA/số (BTC, ETH), để `KillSwitchWorkflow` đang chạy ở Temporal dev tra đúng lệnh đã gửi; symbol khác dùng 10 ký tự SHA-256 — giá nếu sai: hai symbol trùng hash (≈ 2^-40) thì một lệnh đóng bị coi là đã gửi.
- 💰 Ruling (C13): đủ bằng chứng = tổng qty closed-pnl ≥ qty của lệnh, hoặc ≥ qty đã khớp của lệnh vào đã xong (khớp một phần); chưa đủ thì chờ và nhắc mỗi giờ — giá nếu sai: lệnh nằm ở `open` lâu hơn, gỡ bằng `resolve-trade`.
- Ruling (C1, C3): thông báo của sync và kill switch đi qua child `NotifyWorkflow` ABANDON, sau `workflow.patched("ops-notify-in-child")` — core chết không giữ Schedule sync và vòng kill — giá nếu sai: thông báo tới muộn, dồn một loạt khi core sống lại.
- 💰 Ruling (C10): vẫn ghi nhật ký trước rồi báo động; ghi lỗi thì vẫn báo, kèm "không ghi được nhật ký" — giá nếu sai: báo động chậm bằng thời gian thử lại DB.
- 💰 Ruling (C11): không thấy vị thế thì tra lại lệnh vào (≤ 2 phút) trước khi hỏi kill switch; sàn đã huỷ → `failed` — giá nếu sai: báo động "không thấy vị thế" chậm thêm tối đa 2 phút.
- 💰 Ruling (C5): mọi mức chỉnh được đi từ `.env` vào `trading` và `trading-worker`; môi trường và host của sàn thì không, để `.env` không vượt được khoá testnet. Phí và trượt giá bị chặn trong [0, 1) — giá nếu sai: phải sửa compose để đổi host.
- Ruling (C12): thêm `429` (có trong bảng lỗi REST) và `10429` (tài liệu chỉ ghi cho WebSocket) vào nhóm thử lại — giá nếu sai: không.
- Ruling (C15): `entry_price` được sửa theo sàn lúc đóng (hoặc lúc `unknown` → `open`); khi đang mở nhật ký có thể còn giá của tín hiệu — giá nếu sai: giá vào hiển thị lệch nhẹ khi lệnh đang mở.
- 💰 Ruling (re-review I1, controller): `unknown` chỉ tự chuyển khi `find_order` cho thấy lệnh vào của ta khớp > 0; qty cần phủ là qty đã khớp — giao dịch tay cùng cặp không được đóng hay mở lại lệnh của bot — giá nếu sai: lệnh nằm ở `unknown` tới khi người dùng `resolve-trade`.
- 💰 Ruling (re-review M3): `resolve-trade` từ chối mọi lệnh đã khớp (kể cả `unknown`, không chỉ `open`) khi closed-pnl chưa đủ; `--without-pnl` cho qua và được ghi vào event — giá nếu sai: người vận hành phải chạy lại lệnh.
- Ruling (re-review M2): `NotifyWorkflow` gửi hết rồi mới kết thúc Failed nếu mất thông báo; không cần `patched` (chỉ đổi lệnh kết thúc, workflow đang chạy chưa ghi lệnh đó) — giá nếu sai: một run Failed trong Temporal.

## Spec §6 (Khánh duyệt 23/12/2026, đã áp dụng)

Dòng Trading ở `docs/spec.md` §6 đã thay bằng:

| Trading | Bybit API v5 (testnet ở P4, mainnet từ P8) qua `httpx` tự viết, ký HMAC-SHA256 bằng stdlib, không thêm dependency (ADR-013); chỉ báo và backtest tự viết bằng `Decimal` (ADR-014); key sàn là Docker secret chỉ `trading-worker` đọc (ADR-016). Chốt ở P4 (23/12/2026). |

## Điều cần ghi nhớ (chấp nhận, không sửa ở P4)

- T2: hai phá vỡ chồng nhau của `breakout_retest` có thể cho hai retest gần nhau; chấp nhận (một lệnh sống mỗi cặp vẫn chặn).
- T4 / T4c: backtest không mô phỏng gap vượt SL và trượt giá cố định → **lạc quan**; là điều kiện tiên quyết của P8 trước khi tin số
  liệu backtest. Chi phí chân TP và funding không nằm trong ngân sách rủi ro.
- T7: `approval_id` trong API trading luôn `null` (core giữ approval; trading không lưu id). Muốn liên kết thì thêm ở P5+.
- T10: một lượt nghiệm thu đầy đủ (3 smoke Hub + 1 Telegram + seed e2e) dùng đúng 5 lệnh/ngày = `max_trades_per_day`; chạy lại
  cùng ngày (giờ VN) sẽ bị `daily_trade_limit`. Ghi trong runbook.
- Số lệnh/ngày đọc không khoá (`domain/risk.py`): hai lệnh khác cặp cùng lúc có thể thành 6/ngày; mỗi lệnh vẫn ≤ 1% và lỗ ngày vẫn chặn.
- Đóng `qty="0"` chỉ tới `maxMktOrderQty`; size P4 nhỏ hơn rất xa, P8 phải kiểm lại.
