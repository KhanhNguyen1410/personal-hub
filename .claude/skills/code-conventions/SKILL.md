---
name: code-conventions
description: "Dùng khi viết hoặc sửa code Python hay React của repo này (port, use case, adapter, router, test, exception, async, config, component FE). Cặp nên/không nên kèm ví dụ thật từ code có sẵn."
---

# Quy ước code của Personal Hub

Nguồn: spec §10.6–10.7 và `CLAUDE.md`. Ví dụ dưới đây là code thật, mở file để xem đủ.

## Port (Protocol ở `application/`)
- Nên: `Protocol` nhỏ, đặt ở `application/ports.py`, docstring nói rõ hợp đồng (atomic, trả gì). `services/core/src/core/application/ports.py:51` (`LoginAttempts.reserve`).
- Không nên: Protocol cho thứ không đi qua ranh giới I/O; class `XxxManager`/`XxxHelper`.

## Use case (`application/`)
- Nên: `@dataclass(frozen=True, slots=True, kw_only=True)` giữ dependency là field, một `__call__`. `application/login.py:68`.
- Không nên: import adapter hay framework; hàm > 30 statement hoặc > 4 tham số.

## Adapter
- Nên: một câu SQL atomic cho thao tác cạnh tranh, kèm `# WATCH:`. `adapters/db/refresh_tokens.py:32` (`consume`).
- Không nên: đọc rồi ghi (check-then-act); nuốt exception; I/O ra ngoài không timeout (xem `adapters/http/health.py:34`, `asyncio.timeout`).

## Router
- Nên: mỏng, nhận input, gọi use case hoặc port, trả output; scope qua `require_scope`. `adapters/http/me.py:11`.
- Không nên: logic nghiệp vụ, tạo object cụ thể (chỉ `bootstrap.py` làm việc đó).

## Domain
- Nên: dataclass frozen, `repr=False` cho bí mật. `domain/users.py:8`, `users.py:13`. Tiền và giá dùng `Decimal`; `datetime` luôn có timezone UTC.
- Không nên: import framework; `float` cho tiền; Pydantic (chỉ ở ranh giới HTTP, config, contracts).

## Exception
- Nên: cây riêng mỗi service, lỗi cụ thể dẫn xuất từ gốc. `domain/errors.py:4` (`CoreError`). Bắt exception cụ thể, `raise ... from err`.
- Không nên: `except Exception: pass`; ném `ValueError` trần qua ranh giới.

## Async
- Nên: `await` driver async; mọi I/O ra ngoài có timeout.
- Không nên: gọi code blocking (hash mật khẩu, file lớn) trong `async` mà không đẩy ra thread.

## Config
- Nên: `pydantic-settings`, env có tiền tố `HUB_`; thêm biến thì cập nhật `.env.example`. `settings.py:9`, `settings.py:24`.
- Không nên: `os.environ` rải rác; secret trong code.

## Test
- Nên: TDD (viết test, thấy nó đỏ đúng lý do, rồi mới viết code). Tên mô tả hành vi, Arrange–Act–Assert, một hành vi mỗi test. `tests/unit/test_login_backoff.py:20`. Fake ở `tests/support/core_fakes.py`.
- Không nên: skip khi thiếu Docker (integration phải fail); mock trong code production; `sleep` để đợi.
- Test cạnh tranh: fake phải nhường event loop (`await asyncio.sleep(0)`), nếu không `gather` chạy tuần tự và test xanh giả.

## FE (React)
- Nên: chạy `npm run test -w web`, dán dòng FAIL vào `progress.md` **trước** khi viết code; gọi API qua `apiFetch` (`web/src/hub/auth/api.ts:20`).
- Không nên: `localStorage` cho token hay dữ liệu nhạy cảm; `fetch` trần bỏ qua `apiFetch`.

## Chung
- Tên biến, hàm, test, commit: tiếng Anh. Comment giải thích vì sao; học tập dùng `# LEARN:`, `# WATCH:`, `# JAVA≈:` (tiếng Việt).
- Không magic number; hàm ≤ 30 statement, độ phức tạp ≤ 10, ≤ 4 tham số.
