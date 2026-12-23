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

## Cần lưu ý
- Replay: 6 history cũ vẫn xanh, **không thu lại**. S3 dùng patch id `kill-close-skip-reconcile-when-not-sent`; không
  được đổi tên id này (workflow đã chạy với marker sẽ không replay được).
- `approval_orphan_after` lấy từ `approval_ttl_seconds`; đổi `OUTAGE_BUDGET` của `hub_common` thì ngưỡng tự đổi theo.
- Smoke giờ fail ngay nếu kill switch đang bật (dev DB đang halted từ Task 9): release tay sau khi worker chạy được.
- Không sửa: `ExchangeAuthFailed` lúc đặt lệnh vẫn → `unknown` (bảo thủ, xem `rulings.md`).
- Spec §6: đoạn ghi chú phiên bản chưa sửa, chờ Khánh duyệt.

## Còn mở (cần Khánh)
Key Bybit testnet hợp lệ (hiện 10003), bot token mới, đồng ý push để có CI; sau đó `make trading-smoke` ×3 +
`via=telegram`, thu lại history thật, đo RAM worker thật, rồi hỏi merge.
