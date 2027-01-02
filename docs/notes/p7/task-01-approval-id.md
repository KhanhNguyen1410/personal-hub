# Task 1: luồng duyệt trả về cả id

- **Đã làm:** thêm `ask_approval(spec) -> ApprovalResult(id, outcome)`. `request_approval` gọi nó và chỉ trả `outcome` như cũ.
- **Vì sao:** `hub_restart` chạy bằng root phải tự đọc lại đúng dòng duyệt trong `core.approvals`, nên `RecoverWorkflow` cần id.
- **Kiểm:** `uv run pytest libs/hub_common/tests/workflow/test_approval_gate.py`, và replay của `learning`, `trading`.

## Dễ sai

- Chuỗi activity, signal, timer không đổi nên không cần `workflow.patched`. Thêm một bước `await` nào vào `ask_approval` là đổi
  chuỗi đó, và mọi workflow đang chờ duyệt sẽ replay hỏng.
- `ApprovalResult.id` là chuỗi, vì nó đi qua data converter của Temporal như các DTO khác.
