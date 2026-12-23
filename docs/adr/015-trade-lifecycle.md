# ADR-015: Vòng đời một lệnh: `TradeWorkflow` ngắn, journal là sự thật, đặt lệnh một lần rồi chỉ tra cứu

- Trạng thái: chấp nhận (2026-12-22, P4 Task 7; cách A do Khánh chốt, quyết định #11–#14 của plan-p4)

## Bối cảnh

Đặt lệnh trên sàn là thao tác có hậu quả tiền và không idempotent theo nghĩa HTTP: gửi lại sau timeout có thể mở hai vị thế.
Temporal mặc định retry activity; worker có thể chết giữa chừng; người duyệt có thể duyệt muộn khi giá đã đi; kill switch
có thể bật trong lúc chờ duyệt.

## Quyết định

- **Một workflow mỗi tín hiệu, kết thúc ở `open`** (cách A, #11): `prepare_trade` (risk gate 1) → `request_approval` (P3) →
  `recheck_and_size` (risk gate 2, quyết định) → `set_leverage` → `place_entry` → (`reconcile_entry`) → `verify_stop_loss` →
  `mark_open` hoặc `emergency_close` + `unknown`. Đóng lệnh do `trading.sync` ghi. Thứ tự là hợp đồng; đổi phải `workflow.patched`.
- **Journal (Postgres) là sự thật**, workflow là điều phối. Mỗi bước ghi trạng thái/event; `placing` được ghi TRƯỚC khi gửi lệnh,
  cùng `client_order_id`. Bảng chuyển trạng thái (#12) chặn lần gửi thứ hai (`placing → placing` không hợp lệ).
- **Đặt và đóng: `NO_RETRY`.** Mọi lỗi của hai activity này là "không rõ kết quả" → tra theo `clOrdId` (policy `RECONCILE`,
  số lần không giới hạn, dừng theo ngân sách 2 phút) → thấy thì đi tiếp như đã đặt; không thấy thì báo động `critical` trước, rồi
  DB quyết định: chưa commit `placing` → `cancelled_stale` (`order_not_sent`, chắc chắn chưa gửi), đã `placing` → `unknown`.
  Không có nhánh gửi lại.
- **`clOrdId` tất định từ `trade_id`** (#14): worker mới tra được lệnh của worker đã chết.
- **Kill switch:** `transition(→placing)` đọc `halted` dưới khoá `halt_state`; halted → `rejected_by_risk(halted)`, không gửi.
  Risk gate 2 cũng xét `halted` trước mọi điều kiện khác.
- **Không làm được thì không giao dịch:** sàn không đọc được lúc kiểm lại, core không trả lời duyệt → kết thúc lệnh không đặt
  (`cancelled_stale`, `declined`), để cặp tiền không bị giữ chỗ ở `awaiting_approval`.
- **Risk gate 2 không bao giờ tăng qty:** `RecheckRequest` mang `approved_qty` (qty trong lời duyệt); qty gửi đi =
  min(qty size lại theo giá mới, qty đã duyệt), `risk_amount` tính lại theo qty đó (final review S1, controller ruling).
- **Thiếu SL sau khi khớp:** đóng ngay bằng lệnh reduce-only `qty="0"` (Bybit, ADR-013), `clOrdId = "x"+hex[:31]`, cũng
  `NO_RETRY` + tra cứu; lệnh để `unknown` cho người xem. Kết quả đóng có bốn loại: đã đóng · không còn vị thế (`no_position`)
  · **lệnh đóng chết không khớp, vị thế còn** (cancelled/rejected, filled 0) · không rõ. Hai loại cuối luôn báo `critical`,
  kể cả khi đang halted (final review B1).
- **Không trạng thái sống nào kẹt mãi:** sync chuyển `awaiting_approval` quá `TTL + 3 × OUTAGE_BUDGET + 15 phút` (lâu hơn mọi
  lúc workflow còn có thể ghi) sang `cancelled_stale` (`approval_abandoned`) và báo (final review S5).
- **Payload Temporal chỉ có chuỗi cho số** (`SignalDTO`, `OrderPlanDTO`); không bao giờ có key sàn.

## Hệ quả

- Lệnh `unknown` giữ chỗ cặp tiền tới khi sync/người giải quyết: chấp nhận mất cơ hội để không mở vị thế mù.
- Kill switch bật sau khi lệnh đã `placing` vẫn có thể để lệnh vào sàn; `KillSwitchWorkflow` (Task 8) phải đóng theo symbol.
- History ngắn (vài chục event), replay dễ; theo dõi vị thế dài hạn không nằm trong workflow.
- `place_entry`/`emergency_close` có `start_to_close` 60 s (đủ cho ~5 lời gọi sàn 10 s); đổi timeout không đổi chuỗi command.
