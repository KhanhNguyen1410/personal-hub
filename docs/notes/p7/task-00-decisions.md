# Task 0: quyết định, ADR, spec

- **Đã làm:** chốt Q1–Q9 (`rulings.md`), viết ADR-022, 023, 024, sửa spec lên v1.14 ở những dòng Khánh đã duyệt.
- **Vì sao có ADR riêng cho từng việc:** quyền root, cách phát hiện và lịch sử deploy đổi độc lập với nhau.
- **Kiểm:** `git diff main -- docs/spec.md` chỉ có các dòng đã duyệt; `make test s=hub_tools`.

## Còn nợ

- **A1, số đo RAM 24 giờ của staging.** Phải có trước Task 12. Quá 3 GB thì dừng, xem lại. Dòng RAM ở spec §8 ("worker ×4", đúng
  ra là ×3) chỉ sửa khi có số đo, đúng như mục 8 của plan.
- **Spec §0 mục 8** vẫn ghi "Claude viết code, Khánh học bằng cách đọc code". Dòng này chưa nằm trong phần Khánh duyệt.
- **P7b (điều phối flow)** chưa có thiết kế và chưa có trong spec. Bàn sau khi recovery chạy được.

## Dễ nhầm

- `ops` là user quản trị trên VPS (từ P6) và cũng là service mới. User của runner tên là `hub-runner`.
