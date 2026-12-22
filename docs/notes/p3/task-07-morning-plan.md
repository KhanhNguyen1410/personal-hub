# P3 Task 7: `ApprovalGate`, worker `learning`, workflow buổi sáng

## Cách chạy
1. `make up profile="web learning engine"` (worker `learning-worker` lên cùng, tự tạo/cập nhật Schedule).
2. Có task quá hạn trong Hub → `make morning-plan` in workflow id; Hub (hoặc Telegram) có yêu cầu "Dời N task…".
3. Duyệt → các task **còn** quá hạn có `due_date` = hôm nay; từ chối/hết hạn → thông báo "Giữ nguyên hạn".
4. `make morning-plan ttl=60` để thử nhánh hết hạn trong 1 phút.
5. Temporal UI (`http://127.0.0.1:8233`, namespace `hub`) → Schedules → `learning.morning-plan`: 07:00 `Asia/Ho_Chi_Minh`.

## Lệch so với plan (đều có dòng Ruling trong ledger)
- Entry worker là `learning/worker.py` (`python -m learning.worker`), không phải `adapters/temporal/worker.py`:
  adapter không được import `bootstrap` (contract layers).
- `MorningPlanWorkflow.run(self, options: MorningPlanOptions | None = None)`: workflow không đọc env được, nên
  TTL rút ngắn của `make morning-plan ttl=…` đi qua tham số; Schedule không truyền gì → 2 giờ.
- Data converter pydantic (`hub_common.temporal.DATA_CONVERTER`) cho client, worker, env test, replayer.
- Test Schedule dùng `local_temporal_env` (dev server thật): time-skipping server không có Schedule.
- `learning-worker` phụ thuộc `learning-migrate` với `required: false` (để `--profile engine` một mình hợp lệ).
- `make temporal-history` chạy `temporal workflow show` trong image admin-tools (cổng 7233 không ra host).
- Đọc DB trong workflow dùng `DB_WRITE` (cùng ngân sách retry); không thêm hằng số mới.

## Chỗ dễ sai
- Fixture async của test workflow phải `loop_scope="session"` như env, nếu không treo im lặng.
- Hai signal liền nhau rơi vào cùng một activation → chỉ một lần đọc.
- `describe()` của Schedule trả cron dưới dạng `calendars`.
- History do CLI xuất dùng base64 chuẩn: protobuf in `FutureWarning` khi replay (vô hại ở Python 3.15; Python sau
  có thể đổi). Nếu thành lỗi: thu lại history qua SDK (`fetch_history`) thay vì CLI.
- Signal của core mang `str(UUID)` có gạch nối; gate so sánh bằng `uuid.UUID(...)`.
