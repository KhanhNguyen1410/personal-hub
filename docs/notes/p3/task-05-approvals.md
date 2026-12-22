# P3 Task 5: `ApprovalRequest`, API duyệt, signal

## Hợp đồng đã chốt (Task 6, 7, 8 dùng)
- `POST /v1/approvals` (`approval:create`): `{kind, title, details?, workflow_id, idempotency_key, ttl_seconds 30..86400}`
  → 201 mới, 200 trùng key (bản cũ, không gửi thông báo lại).
- `POST /v1/approvals/{id}/decision` (`approval:decide`) `{decision: "approve"|"reject"}` → 200 `Approval`; 404
  `approval-not-found`; 409 `approval-already-decided` / `approval-expired`; 403 `decision-not-allowed` (client khác
  `telegram-bot`). Trường thừa trong body bị bỏ qua (kênh luôn lấy từ token).
- `POST /v1/approvals/{id}/expire` (`approval:create`) → 200 trạng thái cuối.
- `GET /v1/approvals?status=&limit=&cursor=`, `GET /v1/approvals/{id}` (`approval:read`).
- Signal: tên `approval_decided`, một tham số `str(approval_id)`, gửi tới `workflow_id` lưu trong approval.

## Chỗ dễ sai
- `create_app(..., signaler=)`: mặc định đọc `HUB_TEMPORAL_*` lúc khởi động (thiếu `HUB_TEMPORAL_ADDRESS` → core không
  lên). Compose đặt sẵn; test truyền `RecordingSignaler` (`tests/support/core_fakes.py`).
- Temporal chết: request quyết định chờ tới ~3 × 3 s. Đo thật 6,6 s (connect timeout 2 s mỗi lần trong compose).
- Workflow không tồn tại (`NOT_FOUND`) không thử lại.
- `expire` không kiểm `expires_at`: workflow gọi đúng lúc hết hạn theo đồng hồ của nó; lệch vài ms không hại.
- `decided_at` của bản `expired` là lúc hết hạn được ghi; `decided_via` null.
- Test đồng thời: 20 vòng `gather`, chạy 3 lần liên tiếp đều xanh.

## Lệch so với plan
- Port `decide(id, record: DecisionRecord, *, now)`: gom `status, channel, actor` (giới hạn 4 tham số); audit ghi
  trong cùng transaction ở adapter.
- Không có `frozen_clock`: test hết hạn đẩy `expires_at` về quá khứ bằng SQL.
- Problem mới nằm trong `PROBLEMS` của `bootstrap.py` (không có `adapters/http/problems.py`).
