model: sonnet

Làm **Task 6** của `docs/plan-p5.md` (đã duyệt): ba dashboard; FE gửi và hiện mã yêu cầu. Đủ bốn bước, không cần token.

Lưu ý:
- Dùng skill `dataviz` trước khi chọn loại biểu đồ và màu.
- Link trong rule (`deploy/monitoring/loki/rules/fake/errors.yaml`, `prometheus/rules/services.yaml`) đang trỏ tới uid của ba dashboard này; test phải so
  hai bên.
- `hub-trading-worker` không có dữ liệu trên stack dev vì không được bật worker. Panel của nó "No data" là đúng; ghi vào notes là Task 7 kiểm.
- Ảnh chụp dashboard dùng Playwright có sẵn của `web/`. Không chụp được thì ghi rõ và kiểm từng panel bằng API của Grafana thay thế.
- Đã biết: `docker compose up` chỉ với `compose.yaml` sẽ bỏ mất phần quan sát, xem `docs/notes/p5/task-04-stack.md`.
