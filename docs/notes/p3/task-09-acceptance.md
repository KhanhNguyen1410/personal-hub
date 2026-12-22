# P3 Task 9: nghiệm thu `engine-smoke`, e2e, CI, đo RAM

## Cách chạy
- `make up profile="web learning engine"`, `make seed-dev-user`, `make seed-service-clients`, rồi `make engine-smoke`
  (≈ 85 s; kill worker, dừng Temporal, đua 10 vòng Hub ↔ bot, chờ một approval hết hạn với TTL 30 s).
- `make smoke` **không** chạy `test_engine.py` (stack không có profile `engine` sẽ fail); dùng `make engine-smoke`.
- e2e: `make e2e-up && make seed-dev-user && make e2e` (14 test, gồm `approvals.spec.ts`).

## Lệch so với plan
- TTL 30 s truyền bằng `docker compose exec -e HUB_LEARNING_MORNING_APPROVAL_TTL_SECONDS=30` cho riêng lệnh `run-now`,
  không đặt vào env của stack (các test khác cần TTL 2 h).
- Bên "Telegram" trong test đua là token của client `telegram-bot` (lấy trong container `core`, nơi có secret), gửi
  qua gateway cùng lúc với token người dùng; core ghi kênh từ token nên `decided_via` vẫn là `telegram`.
- Cả hai bên đua đều **từ chối**: ai thắng thì ngày của task trên stack cũng không đổi.
- e2e tạo approval bằng `core.adapters.cli request-approval` (stack e2e không có worker); lệnh này giờ chạy được khi
  không có Telegram (chỉ lưu vào Hub, in `telegram: off`).
- `mem_limit` của `learning-worker` và `telegram-bot` nâng 128m → 160m theo số đo (110 và 118 MiB).
- Bước 5 (push nhánh, PR nháp, CI xanh) **chờ Khánh đồng ý push**.

## Chỗ dễ sai
- `test_workflow_resumes_after_worker_is_killed` **duyệt** thật: mọi task quá hạn đang có trên stack dev bị dời sang
  hôm nay (test tính số mong đợi từ trước khi chạy). Stack CI sạch nên chỉ có task của test.
- Workflow id thủ công có độ phân giải 1 giây: test chờ 1 s sau mỗi lần `run-now`.
- `docker compose ... --profile engine` một mình cần `required: false` ở `learning-migrate` (Task 7).
