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
- Ruling (T6): `RecoverInput` có thêm `since` — `details` của yêu cầu duyệt cần nó, workflow không tự biết worker chết từ lúc nào — giá nếu sai: bỏ một field.
- Ruling (T6): sự cố `declined`, `expired`, `failed` giữ nguyên trạng thái khi đóng, không đổi thành `recovered` — trang cho thấy quyết định đã chọn; `closed_at` cho biết lúc nó hết — giá nếu sai: đổi một dòng trong workflow, cần `workflow.patched`.
- Ruling (T6): không gửi được yêu cầu duyệt (core từ chối, hay chết quá 1 giờ) thì ghi `failed` và im 6 giờ — để workflow lỗi thì mỗi phút sinh một sự cố mới — giá nếu sai: core chết lâu rồi sống lại, worker chết có thể phải chờ tới 6 giờ mới được hỏi; `hub-watch` vẫn nhắn điện thoại.
- Ruling (T6): host trả `refused` mà worker sống lại thì ghi `recovered`, không ghi `restarted` như plan — host chắc chắn chưa làm gì, ghi `restarted` là ghi sai — giá nếu sai: đổi một dòng.
- Ruling (T6): đã có yêu cầu đang chạy thì `RunnerSocket` trả `busy: runner-busy` — host (`MaxConnections=1`) sẽ cắt kết nối thứ hai, trông như mất câu trả lời và bị ghi `failed` oan — giá nếu sai: chờ thừa một phút.
- Ruling (T4): `exclusive` ném `LockedError` (con của `DeployError`) khi khoá đang bị giữ — phân biệt "đang deploy, thử lại" với "không dùng được khoá"; so chữ trong thông báo thì đổi câu là sai — giá nếu sai: bỏ một class, `hub_deploy` chạy như cũ.
- Ruling (T4): dùng `docker restart -t 10` thay cho `--time 10` của plan — Docker mới đổi tên dài thành `--timeout`, VPS cài bản mới nhất — giá nếu sai: đổi một chữ.
- Ruling (T4): log bằng `syslog`, không dùng stderr như `hub_deploy` — stderr của script này do Ansible đọc, không vào journal — giá nếu sai: đổi một hàm.
- Ruling (T4): `decided_at` ở tương lai cũng bị từ chối — nếu không, một dòng lệch giờ sẽ còn hiệu lực lâu hơn 15 phút — giá nếu sai: đồng hồ `core` chạy nhanh hơn Postgres thì bị từ chối oan; hai container chung một đồng hồ máy chủ.
- Ruling (T5): unit của runner cài ở role `runner` (`runner_units`), không ở `hub_units` — đổi socket phải mở lại nó, sau khi role này tạo user — giá nếu sai: chuyển hai dòng.
- Ruling (T5): id duyệt sai dạng trả `bad-approval-id` — plan chưa đặt tên cho trường hợp này; trùng với lý do của `hub_restart` — giá nếu sai: đổi một chữ.
- Ruling (T5): `Server` của test máy ảo chuyển sang `hub_tools/testing/server.py`, fixture sang `tests/vm/conftest.py` — hai file test dùng chung một máy đã cài, không chạy playbook hai lần — giá nếu sai: không ảnh hưởng máy chủ.
- Ruling (T5, sau review): giảm timeout của từng lệnh thay cho một hạn chót chung — tổng các số là trần cứng, không cần code tính giờ, và có test cộng lại — giá nếu sai: Docker chậm hơn 10 giây cho `inspect` thì bị báo `failed`; tăng số, test sẽ báo khi vượt trần.
- Ruling (T5, sau review): lệnh gõ tay (`make rollback`) vẫn chỉ đợi khoá 10 giây, chỉ sửa câu thông báo — gõ lại là xong — giá nếu sai: tăng `LOCK_WAIT_SECONDS` của `hub_deploy`.
- Ruling (T7): Docker không trả lời thì giữ nguyên mọi sự cố khác, Postgres chết thì giữ nguyên sự cố im lặng của `ops-worker` — không thấy lỗi không có nghĩa là đã khoẻ; plan chưa nói, làm thẳng thì nhắn "đã hết" sai — giá nếu sai: bỏ một hàm.
- Ruling (T7): `core`, `gateway`, `postgres`, `temporal` không có container cũng là lỗi — container bị xoá không còn trong `docker ps` — giá nếu sai: bản sau bỏ một service trong bốn thì phải sửa `ALWAYS`, nếu không báo nhầm.
- Ruling (T7): Postgres có container chạy mà không trả lời thì báo `postgres: does not answer` — plan chỉ nói tới container — giá nếu sai: bỏ hai dòng.
- Ruling (T7): chỉ thử khoá deploy rồi nhả, không giữ suốt lượt kiểm — giữ thì chính `hub-watch` cản deploy và restart — giá nếu sai: deploy bắt đầu giữa lượt kiểm gây một lần hỏng, chưa đủ ba.
- Ruling (T7): `statuses` nhận `timeout` bắt buộc, khác chữ ký `statuses()` của plan — mặc định 120 giây mỗi lệnh thì Docker treo làm vượt `TimeoutStartSec` — giá nếu sai: đổi chữ ký.
- Ruling (T4, T5, sau `reviewer` 01/01/2027): script root đọc bảng bằng role chủ của nó, `postgres` chỉ hỏi catalog — service bị chiếm gài view là lên superuser, tự ghi được lần duyệt — giá nếu sai: role đổi tên khác `<schema>_svc` thì `hub_restart` và `hub-watch` báo lỗi; sửa `owner_of`.
- Ruling (T5, sau `reviewer` 01/01/2027): giữ `MaxConnections=1` dù hai yêu cầu sát nhau có thể bị cắt — xác suất rất nhỏ và chưa chứng minh — giá nếu sai: một sự cố ghi `failed: no-answer` oan, im 6 giờ; đổi thành 2.
