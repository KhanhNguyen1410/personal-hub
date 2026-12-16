# Task 2: Harness Claude Code · Những điều cần lưu ý

Code: `CLAUDE.md`, `.claude/` · Test: `tools/hub_tools/tests/unit/test_harness.py` · Giải thích: `docs/learn/harness.md`
Kiểm tra: `make test s=hub_tools`

## Dùng thế nào

| Agent | Model | Dùng khi |
|---|---|---|
| `explorer` | haiku | tìm trong nhiều file, trả `file:dòng` |
| `verifier` | haiku | chạy `make` sau mỗi task, trả lỗi đã rút gọn |
| `reviewer` | opus | điểm dừng; ghi diff vào `.claude/tmp/review.diff` trước |

Model mặc định của dự án là `sonnet`; cần Opus thì `/model opus` trong phiên.

## Cần lưu ý

1. **Permissions là lan can, không phải ranh giới bảo mật.** Rule so khớp chuỗi lệnh, nên `git -C . push`
   hay `bash -c '...'` đều lọt.
2. **`dontAsk` của `verifier` bị bỏ qua** khi phiên chính ở auto mode, `acceptEdits` hoặc `bypassPermissions`.
   Lúc đó chỉ còn prompt giới hạn nó. Hook `PreToolUse` để P1.
3. **Plugin đến từ bản sync của tài khoản,** không khai trong repo. Máy khác phải tự cài superpowers,
   code-review, frontend-design.
4. **`CLAUDE.md` tối đa 80 dòng** (có test). Đang 78 dòng: thêm mục mới phải rút mục cũ.
5. **Thêm make target an toàn** thì thêm rule allow riêng; không allow `Bash(make *)`.

## Giới hạn còn lại

- `test_harness.py` chỉ kiểm một số rule `deny`/`ask` bắt buộc, không kiểm toàn bộ danh sách.
- Spec §11.6 ghi plugin "cài ở cấp project", thực tế khác (Khánh sửa spec khi tiện).
