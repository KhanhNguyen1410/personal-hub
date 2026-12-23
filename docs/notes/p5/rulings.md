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
- Ruling (T2): gom log + trace (và metric ở Task 3) vào `hub_common.observe` (`observe_process`, `observe_app`) — 4 service lặp cùng 6 dòng và `create_app` vượt 30 câu lệnh — giá nếu sai: thêm một lớp gọi.
- Ruling (T2): `instrument_engine` dùng thẳng `EngineTracer` — `SQLAlchemyInstrumentor.instrument` vá toàn cục và chỉ nhận engine đầu tiên — giá nếu sai: nâng bản `0.67b2` có thể phải sửa dòng này.
- Ruling (T2): hook ghi đè `http.url`, `http.target`, `http.user_agent` — plan cấm query và header trên span mà instrumentation mặc định ghi cả hai — giá nếu sai: khó tra lỗi do query.
- Ruling (T2): log của `opentelemetry.*` tối đa là `warning` — export là best-effort, Collector chết đã có `ObservabilityDown` — giá nếu sai: lỗi cấu hình OTel chỉ hiện ở mức warning.
- Ruling (T2): nâng `mem_limit` 5 process Python từ 160m lên 192m — số đo 125–131 MiB, quy tắc ≥ 1,3 lần — giá nếu sai: trần rộng hơn cần thiết khoảng 30 MiB mỗi container.
- Ruling (T2): RAM `trading-worker` và `telegram-bot` chỉ đo RSS lúc import — không được dùng key Bybit thật, và không muốn bot nhận tin bằng token sắp đổi — giá nếu sai: số thật chỉ có ở Task 7.
- Ruling (T3): method HTTP lạ gom vào `other` (plan chỉ nói `route`) — client gửi được method bất kỳ, tức là tạo chuỗi tuỳ ý — giá nếu sai: không phân biệt được các method lạ.
- Ruling (T3): đếm sự kiện auth trước khi ghi audit log — DB lỗi thì vẫn thấy các lần đăng nhập — giá nếu sai: số đếm lớn hơn audit log vài dòng khi DB chết.
- Ruling (T3): gauge sync để 0 khi process mới khởi động, đúng chữ "chỉ khi thành công" — giá nếu sai: rule `SyncStale` ở Task 5 phải loại giá trị 0 hoặc xét thời điểm khởi động.
