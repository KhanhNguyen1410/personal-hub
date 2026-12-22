---
name: temporal-testing
description: "Dùng khi viết hoặc sửa workflow/activity Temporal của repo (hub_common.temporal, learning worker) hoặc test của chúng: time-skipping, replay history, giả activity cùng tên, Schedule, workflow.patched, các lỗi đã gặp ở P3."
---

# Test Temporal trong Personal Hub

Ví dụ thật: `libs/hub_common/tests/workflow/test_approval_gate.py`, `services/learning/tests/workflow/`.
Fixture ở `hub_common.testing.temporal`; conftest của thư mục `workflow/` chỉ re-export.

## Chọn loại test
| Cần kiểm | Dùng | Ghi chú |
|---|---|---|
| Logic workflow, chờ lâu (TTL 2 h, retry) | `time_skipping_env` (`WorkflowEnvironment.start_time_skipping`) | Đồng hồ nhảy khi workflow chỉ còn chờ và test đang `await handle.result()` |
| Schedule (`create_schedule`, `describe`) | `local_temporal_env` (`start_local`, dev server thật) | Time-skipping server báo `CreateSchedule ... unimplemented` |
| Code mới còn chạy được history cũ | `replay_directory(path, [Workflow]) == N` | Thư mục rỗng thì fail, không pass |
| Activity (HTTP, SQL) | unit (`httpx.MockTransport`) hoặc integration (Postgres thật) | Gọi method trực tiếp, không cần worker |

## Giả activity
- Đăng ký hàm giả bằng `@activity.defn(name="<tên thật>")`; workflow gọi theo tên nên không biết đó là giả.
- Gom state vào dataclass (`FakeCore` ở `libs/hub_common/tests/support/approval_probe.py`, `FakeLearning`).
- Cần biết workflow đã tới bước nào (để gửi signal đúng lúc): `asyncio.Event` set trong activity giả
  (`core.is_created`, `core.was_read`), không `sleep`.
- Lỗi rồi thành công: đếm số lần gọi, ném `RuntimeError` vài lần đầu; time-skipping bỏ qua backoff.

## Bẫy đã gặp (P3 Task 7)
- **Fixture async treo im lặng**: test chạy `loop_scope="session"` thì fixture async dùng client cũng phải
  `@pytest_asyncio.fixture(loop_scope="session")`.
- **Converter**: mặc định không biết `date`/`UUID`. Repo dùng `DATA_CONVERTER` (pydantic) ở `connect`, env test
  và `Replayer`. Client tự tạo bằng `Client.connect` mà quên converter → payload sai kiểu.
- **Hai signal liền nhau gộp thành một lần đánh thức** (cùng activation). Muốn kiểm "đọc pending rồi chờ tiếp",
  đợi `was_read` rồi mới gửi signal thứ hai.
- Server lưu cron thành `calendars`: `describe()` trả `cron_expressions == []`; kiểm `spec.calendars[0]`.
- Module workflow: import domain/hằng số trong `workflow.unsafe.imports_passed_through()`.
- Workflow ở test phải nằm trong module riêng (`tests/support/…`), không trong file test (sandbox nạp lại module).

## Thu history và replay
1. Chạy thật: `make up profile="web learning engine"`, `make morning-plan` (`ttl=60` để hết hạn nhanh).
2. Khi workflow `COMPLETED`: `make temporal-history wf=<id> out=services/<svc>/tests/workflow/histories/<tên>_v<N>_<nhánh>.json`.
3. Kiểm file không chứa token/mật khẩu (`grep`), commit. **Không sửa history cũ.**
4. Thử phá: đổi thứ tự một activity → replay phải báo `NondeterminismError ... TMPRL1100`; rồi hoàn lại.

## Đổi workflow đã chạy
```python
if workflow.patched("morning-plan-notify-on-approve"):
    await _notify(...)  # nhánh mới
```
Giữ nhánh cũ tới khi không còn run nào bắt đầu trước bản sửa; thêm history mới (`_v2_`) cạnh history cũ.
Đổi tên activity, đổi kiểu tham số, thêm/bớt `execute_activity`, đổi `wait_condition` đều là đổi lệnh: cần `patched`.
