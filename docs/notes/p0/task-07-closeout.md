# Task 7: Tổng kết và review cuối phase · Những điều cần lưu ý

Tài liệu: `docs/learn/p0.md`, `docs/learn/harness.md`, `docs/notes/p0/`
Kiểm tra: `make check`, `gh pr checks`

## Dùng thế nào

Review ở điểm dừng gồm hai lượt: ghi `git diff main...<nhánh>` ra `.claude/tmp/review.diff` rồi gọi
`reviewer`, sau đó chạy `/code-review`.

## Cần lưu ý

1. **Tham chiếu `file:dòng` trong `learn/` lệch dần khi code đổi.** Sửa code thì rà lại (`grep -n ':[0-9]'`).
2. **`review.diff` chỉ gồm phần đã commit.**
3. **Merge bằng tay** sau khi CI xanh.

## Giới hạn còn lại sau P0

Các phát hiện review chưa xử lý nằm trong `progress.md`, mục Task 7. Đáng chú ý trước khi viết code P1:

- `services/` chưa nằm trong coverage, `testpaths` và workspace: gate sẽ xanh giả với service mới.
- `make test db-reset` xoá dữ liệu mà không bị hỏi.
- `DatabaseSettings` nhận `pool_size=0` (không giới hạn) và `max_overflow=-1`.
