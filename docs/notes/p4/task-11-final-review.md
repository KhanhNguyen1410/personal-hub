# Task 11: review cuối, đợt sửa, đóng phase

## Đã sửa (final review `main...ad9fa69`)
- **B1** lệnh đóng khẩn cấp chết không khớp (cancelled/rejected, filled 0) không còn bị báo "không còn vị thế": workflow
  (`_close_now` → `CLOSE_DEAD`, critical cả khi halted) và sync (`_send_close_once` kiểm `order_landed`). Lệnh tự đóng
  thành công khi halted báo "đã đóng khẩn cấp", không ghi công cho kill switch.
- **S1** `RecheckRequest.approved_qty`; `RecheckAndSize` chặn qty ≤ qty đã duyệt (`_capped`), tính lại `risk_amount`.
- **S2** `BybitExchange.close_position` đọc vị thế tối đa 3 lần (0.5 s) trước khi gửi.
- **S3** kill switch không tra cứu khi lỗi đóng chứng minh chưa gửi (`workflow.patched`).
- **S4** 2xx thiếu `retCode` → `ExchangeUnavailable` (lệnh → "không rõ").
- **S5** sync dọn `awaiting_approval` mồ côi (`approval_orphan_after`, mặc định 3 giờ 25 phút) → `cancelled_stale`.
- **S6** `onSettled` dùng `void invalidateQueries`; **S7** smoke dừng khi đã halted; **S8** test JournalPage chờ dòng ghim.
- Gợi ý: `RecheckAndSize` idempotent khi retry; `SEND_TIMEOUT` 60 s; `parse_float=Decimal`; `TradingSettings.risk_limits()`
  dùng chung cho worker và backtest; xoá `recorder.write_fixture`; httpx log ở WARNING trong worker; nhãn "PnL ròng (đã
  trừ phí)"; comment OKX cũ; `# WATCH:` cho số lệnh/ngày không khoá và trần `maxMktOrderQty`.

## Đợt sửa thứ hai (`/code-review high`, C1–C16)
Cả 16 điểm đều đúng (C12 đúng một phần: `10429` chỉ có trong tài liệu WebSocket). Lý do từng quyết định ở `rulings.md`.
- **Kill switch:** giữ SL/TP của vị thế (C8), đóng được mọi symbol (C6), kết thúc ngay khi core chết (C3).
- **Sync:** `unknown` có đường ra (C2), equity đầu ngày (C4), lỗi một cặp không hỏng cả lượt (C7), chờ đủ closed-pnl (C13),
  sửa giá vào (C15), không chờ core (C1).
- **TradeWorkflow:** vẫn báo động khi Postgres chết (C10); lệnh bị sàn huỷ sau khi nhận → `failed` (C11).
- **Còn lại:** giới hạn từ `.env` tới được container (C5, C16), mã lỗi 429 (C12), từ chối đè dòng đang chờ duyệt (C9),
  recorder từ chối tài khoản đang có vị thế hoặc lệnh mở (C14).
- **Sau re-review:** `unknown` đòi lệnh vào của ta đã khớp (I1); `resolve-trade` đòi lý do và closed-pnl đủ (M1, M3);
  `NotifyWorkflow` kết thúc Failed khi mất thông báo (M2).

## Cần lưu ý
- Ba patch id mới: `ops-notify-in-child`, `trade-alert-when-journal-fails`, `trade-recheck-invisible-entry`. 6 history cũ
  replay nhánh cũ; nhánh mới chưa có history riêng, thu cùng lúc với history thật.
- Time-skipping server giữ khoá đồng hồ khi child ABANDON xong sau cha: `finish()` trong `support/ops_fakes.py` trả khoá,
  nếu không các test sau chạy theo giờ thật.
- Replay: 6 history cũ vẫn xanh, **không thu lại**. S3 dùng patch id `kill-close-skip-reconcile-when-not-sent`; không
  được đổi tên id này (workflow đã chạy với marker sẽ không replay được).
- `approval_orphan_after` lấy từ `approval_ttl_seconds`; đổi `OUTAGE_BUDGET` của `hub_common` thì ngưỡng tự đổi theo.
- Smoke giờ fail ngay nếu kill switch đang bật (dev DB đang halted từ Task 9): release tay sau khi worker chạy được.
- Không sửa: `ExchangeAuthFailed` lúc đặt lệnh vẫn → `unknown` (bảo thủ, xem `rulings.md`).
- Spec §6: đoạn ghi chú phiên bản chưa sửa, chờ Khánh duyệt.

## Còn mở (cần Khánh)
Key Bybit testnet hợp lệ (hiện 10003), bot token mới, đồng ý push để có CI; sau đó `make trading-smoke` ×3 +
`via=telegram`, thu lại history thật, đo RAM worker thật, rồi hỏi merge.
