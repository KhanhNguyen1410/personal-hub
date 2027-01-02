# Personal Hub

Hub cá nhân (học tập, trading, ops) kiểu microservices bằng Python, dựng để dùng thật và để học.
`docs/spec.md` là nguồn sự thật. Code hoặc plan mâu thuẫn với spec thì hỏi Khánh, không tự sửa spec.

## Mở và đóng phiên

- Mở: đọc `docs/progress.md`, rồi task đang làm trong `docs/plan-pX.md`.
- Đóng: chạy lệnh kiểm tra của task, cập nhật `docs/progress.md` (kèm bằng chứng) và `docs/learn/`,
  tick checkbox trong plan, commit. Không làm lấn sang task sau.
- P7, P8 cùng luyện code: Khánh viết `domain/`. Claude viết test trước, cho xem test fail, chờ Khánh viết rồi
  review; bí thì gợi ý, chỉ viết hộ khi Khánh nhờ. Phần còn lại Claude viết. Không commit `TODO`.
- Mỗi task thêm một file `docs/notes/pX/task-NN-<tên>.md` ghi những điều cần lưu ý.

## Lệnh

Chỉ chạy qua `make`, không gọi thẳng `ruff`, `mypy`. Cần chạy một test lẻ thì `uv run pytest <path>`.

| Lệnh | Việc |
|---|---|
| `make setup` | cài dependency, tạo `.env` |
| `make lint` / `make format` | kiểm tra / tự sửa style |
| `make types` | mypy strict |
| `make test [s=<package>]` | toàn bộ test, hoặc một package |
| `make test-unit` | test không cần Docker |
| `make web-check` / `web-dev` | lint + tsc + vitest cho FE / dev server |
| `make obs-up/obs-smoke/obs-down` | nghiệm thu quan sát trên stack giả (`make down` trước) |

`make help` là danh sách đúng nhất. `imports`, `check` có từ P0 Task 3; `up`, `down`, `smoke`, `db-*` từ Task 5.

## Kiến trúc (spec §10.6)

- Phụ thuộc chỉ đi vào trong: `adapters → application → domain`. `domain` không import framework.
- Port là `typing.Protocol`, đặt ở `application/`. Chỉ `bootstrap.py` tạo object cụ thể.
- Router và activity làm mỏng: nhận input, gọi use case, trả output.
- Code production không import `hub_tools`.

## Code (đầy đủ ở spec §10.6–10.7)

- Tiền và giá dùng `Decimal`, không dùng `float`. `datetime` luôn có timezone (UTC).
- Pydantic chỉ ở ranh giới (HTTP, config, contracts). Domain dùng `@dataclass(frozen=True, slots=True, kw_only=True)`.
- Logic không có trạng thái thì viết hàm. Không có class `XxxManager`, `XxxHelper`, `XxxUtils`.
- Chỉ tạo `Protocol` ở ranh giới I/O hoặc khi test cần thay thế.
- Bắt exception cụ thể, `raise ... from err`. Không nuốt lỗi. Mỗi service có cây exception riêng.
- Không gọi code blocking trong `async`. Mọi I/O ra ngoài có timeout.
- Config qua `pydantic-settings`, env tiền tố `HUB_`; thêm biến thì cập nhật `.env.example`.
- Hàm ≤ 30 statement, độ phức tạp ≤ 10, ≤ 4 tham số. Không có magic number.
- Tên biến, hàm, test, commit message: tiếng Anh. Comment giải thích vì sao, không lặp lại code.

## Test

- TDD: viết test, xem nó fail đúng lý do, rồi mới viết code.
- Tên test mô tả hành vi. Arrange–Act–Assert, mỗi test một hành vi.
- Integration test dùng hạ tầng thật. Thiếu Docker thì test phải fail, không được skip.

## Định nghĩa xong (spec §10.5)

- Đã chạy thật và ghi output vào `progress.md`. Không có bằng chứng thì chưa xong.
- Code production không có `TODO`, `pass`, `NotImplementedError`, mock, secret.
- Lint, type, test xanh; coverage ≥ 85% cho `domain/`, ≥ 70% cho cả package.

## Comment học tập (viết tiếng Việt)

`# LEARN:` vì sao làm vậy · `# WATCH:` chỗ dễ sai · `# JAVA≈:` so với Java/Spring.

## Model và token (spec §11.7)

- Opus: plan, ADR, thiết kế, debug khó. Sonnet: code theo plan. Haiku: qua `explorer`, `verifier`.
- `explorer`: tìm trong nhiều file. `verifier`: chạy kiểm tra sau mỗi task. `reviewer`: ở điểm dừng; agent
  này không có Bash nên ghi diff trước: `mkdir -p .claude/tmp`, `git diff main...HEAD > .claude/tmp/review.diff`.
- Code chính viết ở phiên chính, không giao cho subagent.
- Mỗi task một phiên, xong thì `/clear`. Prompt chỉ rõ file bằng `@path` và tiêu chí xong.
- File này ≤ 80 dòng; chi tiết của service để ở `services/<svc>/CLAUDE.md`. Output lệnh chỉ in phần lỗi.
- Plan phải đủ rõ để Sonnet không phải đoán. Làm lại vì plan mơ hồ thì ghi nguyên nhân vào `progress.md`.
- Sắp hết hạn mức: dừng, ghi việc dở dang vào `progress.md`. Sonnet debug thất bại 2 lần: chuyển Opus.

## Môi trường: WSL2 Ubuntu (ADR-005)

- Chạy mọi lệnh trong WSL. Recipe make là một lệnh đơn, không dùng cú pháp shell; logic đặt ở `hub_tools`.
- File text dùng LF. Postgres của dự án ở cổng 15432, vì 5432 đã bị Postgres trên Windows chiếm.
