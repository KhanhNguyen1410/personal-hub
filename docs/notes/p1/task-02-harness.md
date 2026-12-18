# Task 2: Harness P1 · Những điều cần lưu ý

Code: `tools/hub_tools/src/hub_tools/hooks/`, `.claude/settings.json`, `.claude/agents/verifier.md`
Kiểm tra: `make check`; phép thử auto mode ở `docs/learn/harness.md` mục P1

## Cần lưu ý

1. **`verifier_guard` là whitelist `fullmatch`.** Thêm lệnh make mới cho verifier thì sửa `ALLOWED` **và** thân bài `verifier.md` (test giữ hai thứ này khớp nhau).
2. **`make web-check` chưa tồn tại** (Task 11 tạo). Guard cho phép sẵn.
3. **`after_edit` chạy ruff `--fix` rồi test unit của package.** Sửa file thì Claude có thể thấy file đổi: đọc lại trước khi `Edit` tiếp.
4. **Lỗi từ hook là thông tin, không phải chặn:** `PostToolUse` chạy sau khi file đã ghi.
5. **Hook dùng `sys.executable -m ruff/pytest`,** nên phải chạy qua `uv run` (đã có trong `command`).
6. **Không thể ép `verifier` thật gọi lệnh sai:** model tuân prompt. Hook chỉ được thử bằng agent tạm cùng frontmatter.
