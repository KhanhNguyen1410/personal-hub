# P7 · Các quyết định (ruling) trong lúc làm

Mỗi dòng: **quyết định — vì sao — giá nếu sai**.

- Ruling (T0, Khánh 28/12/2026): theo toàn bộ khuyến nghị Q1–Q9 của plan — lý do ghi ở mục 1 của plan và ADR-022, 023, 024 — giá nếu sai: xem từng ADR.
- Ruling (T0, Khánh 28/12/2026): P7 và P8 cùng luyện code, Khánh viết `domain/`, Claude viết test trước rồi review — mục tiêu là biết viết Python và hiểu recovery, flow automation — giá nếu sai: chậm hơn; Khánh nhờ thì Claude viết.
- Ruling (T0, Khánh 28/12/2026): làm Task 6 trước Task 4 và 5 — thấy cả flow chạy trên máy dev với runner giả rồi mới đụng quyền root — giá nếu sai: phần `sudo` không chạy được dưới systemd (chưa chứng minh trên máy ảo) thì phải sửa lại đoạn nối runner; flow và domain gần như không đổi.
- Ruling (T0, Khánh 28/12/2026): `next_status` nhận `problem: str | None` thay cho `detail: str` — `None` là khoẻ, mypy kiểm được; so chuỗi `"ok"` thì gõ nhầm là sai trạng thái — giá nếu sai: đổi một chữ ký.
- Ruling (T0, Khánh 28/12/2026): quyết định bước tiếp theo của `RecoverWorkflow` là hàm thuần ở `domain/recovery.py` — test không cần Temporal, và là phần Khánh viết — giá nếu sai: workflow import domain, nên đổi luật khi đã có history thì vẫn phải `workflow.patched`.
- Ruling (T0): chưa có số RAM 24 giờ (A1) vẫn làm tiếp trên máy dev — không có gì lên VPS trước khi merge — giá nếu sai: phải giảm RAM hoặc đổi gói trước Task 12.
- Ruling (T3): lỗi của use case và adapter đặt ở `application/errors.py`, không thêm vào `domain/errors.py` — file domain do Khánh viết và chỉ nên giữ lỗi của luật — giá nếu sai: chuyển bốn class sang file khác.
- Ruling (T3): Temporal không trả lời thì cả lượt kiểm không lưu gì — trang thấy số cũ dần, đúng với cảnh báo "số liệu đã cũ" — giá nếu sai: lúc đó cũng không thấy `core` chết trên trang; `hub-watch` (Task 7) canh `core` từ host.
