---
name: phase-close
description: Đóng một phase (P0, P1, P2...) của Personal Hub, gồm chạy kiểm tra cuối, đối chiếu nghiệm thu, rà tài liệu, tạo review.diff và gọi reviewer. Chỉ chạy khi người dùng gõ /phase-close.
disable-model-invocation: true
---

# Đóng phase

Chạy theo thứ tự; bước nào đỏ thì dừng và báo, không bỏ qua. **Không push.**

1. `make check`, `make smoke`, `make e2e` (cần `make up`, `make seed-dev-user`). Ghi output rút gọn.
2. Mở bảng "Nghiệm thu" của `docs/plan-pX.md`, đối chiếu từng dòng với bằng chứng thật vừa có.
3. Rà `file:dòng` trong `docs/learn/`: với mỗi tham chiếu, `grep -n` kiểm tra dòng vẫn đúng; sửa chỗ lệch.
4. Ghi: `docs/progress.md` (kèm bằng chứng), `docs/learn/pX.md`, `docs/notes/pX/`, `docs/learn/harness.md` (số đo phase).
5. `mkdir -p .claude/tmp && git diff main...HEAD > .claude/tmp/review.diff`, rồi gọi agent `reviewer`.
6. Báo kết quả review cho Khánh. Merge và push do Khánh quyết theo quy trình của plan.
