# ADR-012: Trạng thái duyệt nằm trong DB, signal chỉ đánh thức

- Trạng thái: chấp nhận (2026-12-22, P3 Task 5)

## Bối cảnh

Workflow (ví dụ "kế hoạch buổi sáng") dừng chờ người duyệt từ Hub hoặc Telegram, hết hạn thì từ chối (spec §2.4, §4.4).
Hai kênh có thể bấm cùng lúc; Temporal hoặc worker có thể chết đúng lúc người bấm. Chỉ `core` gửi signal.

## Quyết định

- Bảng `core.approvals` là **nguồn sự thật**. Mọi thay đổi trạng thái là **một câu SQL nguyên tử**:
  - quyết định: `UPDATE ... SET status, decided_at, decided_via WHERE id AND status='pending' AND expires_at > now
    RETURNING *`, cùng transaction với dòng audit `approval_decided`. 0 dòng → đọc lại: hết hạn → 409
    `approval-expired`, còn lại → 409 `approval-already-decided`.
  - hết hạn: `UPDATE ... SET status='expired' WHERE id AND status='pending' RETURNING *`; 0 dòng → trả trạng thái
    hiện có (bên quyết định có thể đã thắng).
- **Commit rồi mới signal.** Signal `approval_decided` (payload `str(approval_id)`) chỉ nói "đọc lại DB". Signal lỗi:
  thử 3 lần (0,2 s, 0,4 s; mỗi lần ≤ 3 s gồm cả connect), rồi log `approval_signal_failed`, **không** rollback, không
  ném. `NOT_FOUND`/`INVALID_ARGUMENT` không thử lại.
- Workflow (`hub_common.temporal.approval`, Task 7) chờ signal **có timeout tới `expires_at`**; bị đánh thức thì đọc DB;
  tới hạn thì gọi `expire` và theo kết quả nó trả.
- Kênh quyết định lấy từ `sub` của token: `client:telegram-bot` → `telegram`, UUID người dùng → `hub`, client khác → 403
  `decision-not-allowed`. Body không mang kênh.
- Tạo approval idempotent theo `idempotency_key` (`ON CONFLICT DO NOTHING`, trùng thì 200 bản cũ); thông báo
  `approval_requested` chỉ gửi lần tạo đầu, sau commit.
- `core` kết nối Temporal lười; không `depends_on`; Temporal chết không ảnh hưởng `/health/ready` hay login.

## Hệ quả

- Mất signal (Temporal chết, worker tắt) chỉ làm workflow biết muộn tới lúc hết hạn; kết quả vẫn đúng theo DB
  (Review Focus 1). Quyết định và hết hạn trùng lúc: đúng một câu UPDATE thắng; workflow theo bên thắng (Review Focus 2).
- Khi Temporal chết, request quyết định chờ thêm tới ~10 s (3 lần × timeout) rồi vẫn 200. Đo thật: 6,6 s.
- ⚠️ P4 (trading) có thể cần thêm "quyết định quá cũ thì không đặt lệnh": workflow biết `decided_at`.

## Phương án đã loại

- **Signal trong transaction:** signal gửi xong nhưng commit lỗi → workflow thấy quyết định không tồn tại; và giữ
  transaction qua một lời gọi mạng làm chiếm connection của pool nhỏ.
- **Outbox (bảng chờ gửi + tiến trình gửi lại):** đúng hơn về "chắc chắn gửi", nhưng không cần vì workflow tự đọc DB
  khi hết hạn; thêm một tiến trình và một bảng để vận hành.
- **Trạng thái nằm trong workflow (signal mang quyết định):** hai kênh cùng gửi thì workflow phải tự phân xử; Hub muốn
  liệt kê yêu cầu đang chờ lại phải query Temporal.
- **Child workflow trong `core`:** `core` không có worker (quyết định #7, #8).
