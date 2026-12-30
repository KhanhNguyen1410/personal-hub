# Task 3: phát hiện worker chết

- **Đã làm:** `CheckHealth` hỏi Temporal và `/health/ready`, so với lần trước bằng `next_status` (Khánh viết), lưu vào Postgres.
  `GET /v1/health`, `/v1/incidents`, `/v1/incidents/{id}` đọc lại. Bài tập domain: [task-03-domain-exercises.md](task-03-domain-exercises.md).
- **Chưa có:** chưa ai gọi `CheckHealth` định kỳ. Schedule và `ops-worker` ở Task 6, nên `/v1/health` vẫn rỗng khi chạy thật.
- **Kiểm:** `make test s=ops`.

## Dễ sai

- **Worker chết vẫn còn trong danh sách poller vài phút.** Phải so giờ poll cuối, không được chỉ xem danh sách rỗng.
- **Temporal im lặng thì không lưu gì cả**, kể cả của `core`. Trang thấy số liệu cũ dần, thay vì thấy mọi worker "chết".
- `checked_at` của trang là cái **cũ nhất** trong các component, để một số liệu bị kẹt không bị số mới che mất.
- `CheckHealth` đọc rồi ghi. Hai lượt chạy cùng lúc, hoặc một activity bị Temporal chạy lại sau khi đã lưu, sẽ đếm `misses`
  hai lần trong một phút. Task 6 phải dùng overlap `SKIP` và xử lý việc chạy lại.
- Lỗi của use case và adapter ở `application/errors.py`; `domain/errors.py` chỉ giữ lỗi của luật nghiệp vụ. Cả hai cùng gốc `OpsError`.
- Tên lạ trong `HUB_OPS_WATCHED` làm service không khởi động. Thêm thứ cần canh thì thêm vào `Component`.
