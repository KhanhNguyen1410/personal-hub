# P5 · Các quyết định (ruling) trong lúc làm

Mỗi dòng: **quyết định — vì sao — giá nếu sai**. Quyết định đã chốt trước khi làm nằm ở bảng cuối `docs/plan-p5.md`.

- Ruling (T0): một contract import chung cho 4 lớp `application` thay vì 4 contract — cùng một luật, một chỗ sửa — giá nếu sai: thông báo lỗi dài hơn.
- Ruling (T0–T4): không review từng task bằng subagent; `verifier` cuối Task 2 và 4, review toàn nhánh ở Task 8 — đúng yêu cầu của Khánh — giá nếu sai: lỗi thiết kế lộ muộn hơn.
- Ruling (T1): test Temporal chạy với `TracerProvider` thật (`hub_common.testing.tracing`) — `TracingInterceptor` chỉ chuyển baggage khi có span thật, và Task 2 luôn cài provider — giá nếu sai: process quên `configure_tracing` thì activity rơi về `workflow_run_id`.
- Ruling (T1): lọc bản log uvicorn của lỗi 500 đã được handler ghi (`mark_reported`) — bản đó không có `request_id`, một lỗi thành hai cảnh báo — giá nếu sai: mất một dòng trùng.
- Ruling (T1): `hide_parameters=True` cho engine SQLAlchemy (ngoài danh sách của plan) — lỗi SQL in hash mật khẩu và hash token vào log lưu 7 ngày — giá nếu sai: gỡ lỗi SQL phải tự tìm tham số.
- Ruling (T1): sửa `activity_retry_lint` để bỏ qua `super().execute_activity` — interceptor không phải lời gọi activity từ workflow — giá nếu sai: một workflow gọi qua `super()` không bị bắt.
- Ruling (T1): CLI `request-approval` của `core` cũng dùng `internal_client` — nó gọi `telegram-bot` — giá nếu sai: không.
- Ruling (T0–T4): chạy đúng các phần của `make check` nhưng chia test thành nhiều tiến trình song song rồi gộp coverage — cùng test, cùng ngưỡng, 1,5 phút thay vì 6 — giá nếu sai: lỗi chỉ hiện khi chạy tuần tự; `make check` nguyên bản chạy lại ở Task 4.
