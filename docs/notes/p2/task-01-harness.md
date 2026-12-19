# P2 Task 1: harness P2

- `services/core/CLAUDE.md` có số dòng bị test chặn (≤ 60). Service mới (`learning`, Task 2) phải có file này mới qua `make test s=hub_tools`.
- `code-conventions` trích `file:dòng` từ code thật; khi sửa các file đó, dòng có thể lệch. `phase-close` bước 3 chỉ rà `docs/learn/`, **không** rà số dòng trong skill này. Rà tay ở cuối phase.
- `description` của skill không được chứa `: ` trần (hỏng YAML); bọc trong dấu nháy.
- Phép thử (b) chưa chứng minh `CLAUDE.md` con được nạp tự động; chỉ chứng minh agent tìm và đọc nó.
