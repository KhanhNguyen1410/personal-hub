## Quy tắc chung của phiên chạy tự động

Bạn chạy một mình: **không có ai trả lời câu hỏi, không có ai bấm duyệt**. Lệnh bị từ chối thì không thử lách bằng cách khác.

**Đọc trước:** "Trạng thái hiện tại" trong `docs/progress.md`; phần task này, "Global Constraints", "Review Focus" và "Quyết định đã chốt" của
plan; `docs/notes/p5/rulings.md` và ghi chú của task ngay trước trong `docs/notes/p5/`.

**Cách làm:**
- Skill `superpowers:executing-plans`, code ở phiên chính. `code-conventions` khi viết Python hoặc React, `temporal-testing` khi test Temporal.
- TDD: thấy test đỏ đúng lý do rồi mới viết code. Không bỏ hay giảm test để xanh.
- Chỉ làm task này. Không chạy bước "final review" hay "finishing a development branch" của skill; review cả nhánh nằm ở Task 8.
- Chỗ plan chưa nói mà không đổi phạm vi: tự chọn, ghi lý do vào `docs/notes/p5/rulings.md`.
- Đóng task: chạy thật như plan yêu cầu, `make check` xanh, tick **đúng những bước đã làm**, cập nhật `docs/progress.md` (kèm bằng chứng, và mục
  "Trạng thái hiện tại"), `docs/learn/p5.md`, `docs/notes/p5/task-NN-<tên>.md`, rồi một commit theo tên trong plan. Cuối cùng `make down`.
- Báo trung thực: bước nào chưa làm hay chưa kiểm được thì ghi đúng như vậy trong `progress.md`.

**Giới hạn:**
- Chỉ commit trên máy, ở nhánh hiện tại. Không push, không PR, không merge, không đổi nhánh.
- Không gọi Bybit, không dùng key thật, không chạy `make trading-*`, không bật profile `trading-worker` trên stack dev.
- Không đọc `.env`, `var/secrets`, `var/keys`. Không release kill switch trên DB dev, không `db-reset`.
- Không sửa code workflow hay file history. Không thêm dependency ngoài plan. Không sửa spec. Không sửa `docs/autopilot/`, `hub_tools/autopilot.py`
  hay `.claude/`.
- Không gửi tin Telegram thật. Token chưa có, và `make up` với `observability` đòi hai file secret. Khi cần bật cụm quan sát để kiểm: tạo hai file
  **giả** trong một thư mục tạm ngoài repo, đặt biến shell `HUB_ALERT_SECRETS_DIR` trỏ tới đó khi gọi `make up`, rồi dừng container `alertmanager`
  nếu nó không trỏ tới máy nhận giả. Cần đăng nhập Grafana: đặt biến shell `HUB_GRAFANA_ADMIN_PASSWORD` (giá trị tạm) khi `make up`.

**Dừng khi:** plan mâu thuẫn với spec hoặc code thật; phải sửa workflow hay history; cần quyền, secret hoặc dependency ngoài plan; một lỗi sửa 2 lần
chưa xong mà chưa rõ nguyên nhân gốc. Khi dừng: ghi việc dở vào `docs/progress.md`, chỉ commit phần đã xanh.

**Dòng cuối cùng của câu trả lời cuối** phải là đúng một trong hai:
- `AUTOPILOT: DONE` khi mọi bước được giao đã xong, đã kiểm và đã commit.
- `AUTOPILOT: STOPPED <lý do trong một câu>` trong mọi trường hợp khác.
