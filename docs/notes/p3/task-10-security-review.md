# P3 Task 10: review bảo mật và đóng phase

## Review
- `reviewer` (Opus) trên `git diff main...HEAD` với 8 trọng tâm của plan + `/code-review high`.
- Kết quả: 0 Critical. Sửa: I1, I2, M1 (chấm lại Important theo hậu quả), CR1, CR2; mỗi mục có test đỏ trước.

| Mục | Vấn đề | Sửa |
|---|---|---|
| I1 | Lỗi lấy service token (trong `httpx.Auth`) lọt `except httpx.HTTPError`: secret sai bị thử lại 5 lần/activity, mỗi lần một cảnh báo | `ServiceTokenRejected` → `PermanentActivityError`, `ServiceTokenUnavailable` → `CoreCallFailed`; `client_secret` bắt buộc khác rỗng |
| I2 | core/Postgres chết lúc 07:00 hoặc lúc tới hạn: 5 lần thử ≈ 15 s rồi workflow fail, ngày đó mất kế hoạch, approval kẹt `pending` | `OUTAGE_TOLERANT` + `schedule_to_close_timeout=OUTAGE_BUDGET` (1 h, bằng catchup) cho mọi activity của gate và workflow |
| M1 | Signal có payload không phải UUID làm handler ném lỗi → workflow kẹt vĩnh viễn (fail ở mọi lần replay) | bắt lỗi, log, bỏ qua |
| CR1 | Tóm tắt ngày đông việc > 4 000 ký tự → core 422 → lỗi vĩnh viễn | cắt tiêu đề 150 ký tự, cả tóm tắt ≤ 3 500 |
| CR2 | Client `notify:send` gắn được nút Duyệt cho approval bất kỳ | bỏ `approval_id` khỏi `POST /v1/notifications` (`extra="forbid"` → 422) |

## Để lại (minor, ghi trong ledger và progress)
- M2 biến thể đường dẫn `/v1/auth/token` qua gateway (`%74oken`, `./`, `//`) chưa có test.
- M3 test giới hạn form của token endpoint chưa phân biệt được (thiếu ca > 4 KiB, ca nhiều trường kết thúc bằng `&`).
- M4 cảnh báo `service_token_denied` không gộp; argon2 64 MiB mỗi lần, endpoint không giới hạn đồng thời.
- M5 bot timeout 10 s gần bằng trường hợp xấu nhất của signaler khi Temporal chết (~9,6 s): bot có thể báo "bận" dù đã ghi.
- M6 `details` của approval không giới hạn kích thước.

## Chỗ dễ sai
- Đổi `retry_policy` hay timeout của activity **không** phá replay (không phải lệnh mới); đổi thứ tự/thêm activity thì có.
- `OUTAGE_TOLERANT` luôn đi cùng `schedule_to_close_timeout`; một mình nó là ~1,6 giờ thử.
