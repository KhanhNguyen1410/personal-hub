# Nhật ký tiến độ

> Mỗi phiên Claude Code **bắt đầu** bằng việc đọc file này và **kết thúc** bằng việc cập nhật nó (spec §11.5).
> Mục mới nhất đặt trên cùng.

## Trạng thái hiện tại

- **Phase:** P0 Nền móng, plan đã duyệt, chưa bắt đầu code
- **Đang làm dở:** không có
- **Bước tiếp theo:** mở phiên mới (Sonnet) cho Task 1
- **Đang bị chặn bởi:** không có. Task 0 đã xong (make 4.4.1, gh 2.106.1 đã đăng nhập, Docker 29.6.2). Khởi động lại app Claude trước Task 1 để phiên mới nhận PATH có `make` và `gh`

| Phase | Trạng thái | Plan |
|---|---|---|
| P0 Nền móng | 🟢 Plan đã duyệt | [plan-p0.md](plan-p0.md) |
| P1–P8 | ⚪ Chưa bắt đầu | – |

---

## Mẫu cho mỗi mục

```markdown
### YYYY-MM-DD · P0 / Task N: <tên>
- **Đã làm:**
- **File đã đổi:**
- **Lệnh để chạy / kiểm tra:**
- **Bằng chứng:** <output rút gọn, tối đa 10 dòng>
- **Câu hỏi mở:**
- **Bước tiếp theo:**

| Model | Số phiên | Số lần làm lại | Nguyên nhân làm lại | Sửa gì trong harness | Chạm hạn mức? |
|---|---|---|---|---|---|
| | | | thiếu context / sai quy ước / plan hoặc prompt mơ hồ / khác | | |
```

Cùng một lỗi xuất hiện lần thứ 2 thì phải sửa harness (CLAUDE.md, skill hoặc hook), không chỉ sửa code (§11.6).

---

## Nhật ký

### 2026-12-16 · P0 / Lập plan
- **Đã làm:** đọc spec v1.5, kiểm tra công cụ trên máy và version thư viện, viết plan P0 gồm Task 0 và 7 task code. Chưa viết code, chưa commit.
- **File đã đổi:** `docs/plan-p0.md` (mới), `docs/progress.md` (mới)
- **Lệnh để chạy / kiểm tra:** chưa có, đọc `docs/plan-p0.md`
- **Phát hiện:**
  - Máy thiếu `make` và `gh`; Docker Desktop đang tắt.
  - Cổng 5432 đang bị một Postgres cài sẵn trên Windows chiếm, nên dự án dùng 15432.
  - Các thư viện quan trọng ở §6 đều dùng được với Python 3.15.
  - `core.autocrlf=true`, cần `.gitattributes` để script chạy được trong container.
- **Quyết định của Khánh:** repo public; `git push` hỏi từng lần, chặn hẳn force push; các mục 🟡 theo đề xuất
- **Câu hỏi mở:** không có
- **Bước tiếp theo:** Task 0

| Model | Số phiên | Số lần làm lại | Nguyên nhân làm lại | Sửa gì trong harness | Chạm hạn mức? |
|---|---|---|---|---|---|
| Opus | 1 | 0 | – | – | Không |
