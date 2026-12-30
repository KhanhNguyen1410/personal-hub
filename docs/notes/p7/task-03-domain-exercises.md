# P7: bài tập domain của Khánh

> Mở file này để biết đang ở bài nào. Khánh viết code trong `services/ops/src/ops/domain/`, Claude viết test trước và review.
> Lý thuyết và các lỗi đã gặp: [python-exception.md](../../learn/python-exception.md), [python-dataclass.md](../../learn/python-dataclass.md).

| Bài | File | Việc | Trạng thái |
|---|---|---|---|
| 1 | `errors.py` | Đặt tên cho các kiểu từ chối | ✅ Đạt |
| 2 | `playbooks.py` | Chốt chặn: chỉ cho đi tiếp việc có trong whitelist | ✅ Đạt (29/12/2026) |
| 3 | `health.py` | Khi nào coi một worker đã chết | ✅ Đạt (30/12/2026) |
| 4 | `recovery.py` (Task 6) | Restart, thôi, hay bỏ cuộc | ✅ Đạt (30/12/2026) |
| 5 | `deploys.py` (Task 8) | Đọc lịch sử deploy | ⚪ Đề viết khi tới Task 8 |

**Mỗi lần làm xong một bài:** `Ctrl+S`, rồi

```bash
make format
make lint
uv run pytest services/ops/tests/unit/test_playbooks.py   # đổi tên file theo bài
```

## Bài 1: `errors.py`

Khi `ops` từ chối một yêu cầu thì phải nói được vì sao. Mỗi lý do là một class:

| Class | Xảy ra khi |
|---|---|
| `OpsError` | cha chung, kế thừa `Exception` |
| `PlaybookNotAllowed` | playbook không có trong whitelist |
| `ServiceNotAllowed` | service không được phép restart |
| `InvalidApprovalId` | id duyệt không phải UUID |

## Bài 2: `playbooks.py`

`allow()` nhận ba chuỗi. Hợp lệ thì trả `PlaybookRequest`, sai thì ném đúng loại lỗi của bài 1:

```
allow("restart_service", "learning-worker", "<uuid>")  → PlaybookRequest(...)
allow("site.yaml",       "learning-worker", "<uuid>")  → ném PlaybookNotAllowed
allow("restart_service", "postgres",        "<uuid>")  → ném ServiceNotAllowed
allow("restart_service", "learning-worker", "abc")     → ném InvalidApprovalId
```

## Bài 3: `health.py`

Mỗi 60 giây `ops` kiểm từng thành phần một lần. Bài này quyết định khi nào coi nó đã chết (ADR-023):

- Quá **120 giây** không nhận việc là một lần hỏng (miss).
- **Hỏng 2 lần liên tiếp** mới là chết. Mỗi lần deploy, worker vắng vài giây; báo ngay lần đầu là báo động giả.
- Một lần khoẻ thì xoá sạch số lần hỏng.

| Lần kiểm | `problem` | `misses` sau đó | `healthy` |
|---|---|---|---|
| 1 | `None` | 0 | `True` |
| 2 | `"no poller"` | 1 | `True` (chưa vội kết luận) |
| 3 | `"no poller"` | 2 | `False` (chết) |
| 4 | `None` | 0 | `True` |

Cần viết:

```python
STALE_AFTER: Final = timedelta(seconds=120)
MISSES_BEFORE_DOWN: Final = 2

# dataclass ComponentStatus: component, healthy, misses, detail, checked_at, changed_at


def is_polling(last_poll: datetime | None, now: datetime) -> bool: ...


def next_status(
    previous: ComponentStatus | None, *, component: str, problem: str | None, now: datetime
) -> ComponentStatus: ...
```

- `problem=None` là khoẻ, `detail` thành `"ok"`. Có chữ là hỏng một lần, `detail` là chính chữ đó.
- `previous=None` là lần kiểm đầu tiên.
- `changed_at` chỉ đổi khi `healthy` đổi. `checked_at` thì lần nào cũng đổi.
- Không gọi `datetime.now()` trong domain; giờ được truyền vào qua `now`. JAVA≈: inject `Clock`.

**Phần A:** `STALE_AFTER` và `is_polling()`. Đúng 120 giây vẫn tính là sống, 121 giây mới là hỏng; `None` (chưa từng poll) là hỏng.
Hai phần cùng một file test, nên tới khi có đủ `ComponentStatus` và `next_status` thì test mới import được. Kiểm phần A:

```bash
uv run python -c "from datetime import *; from ops.domain.health import is_polling as f; n=datetime.now(UTC); print([f(n-timedelta(seconds=s), n) for s in (52, 120, 121)], f(None, n))"
```

Mong đợi: `[True, True, False] False`.

**Phần B:** `ComponentStatus`, `MISSES_BEFORE_DOWN`, `next_status()`. Kiểm: `uv run pytest services/ops/tests/unit/test_component_health.py`.
`next_status()` trả lời lần lượt ba câu, mỗi câu ra một biến:

1. `misses`: khoẻ thì 0; hỏng thì số cũ cộng 1 (chưa có `previous` thì số cũ là 0).
2. `healthy`: `misses` còn nhỏ hơn `MISSES_BEFORE_DOWN`.
3. `changed_at`: lần kiểm đầu tiên hoặc `healthy` vừa đổi thì là `now`; còn lại giữ của `previous`.

Lỗi đã gặp ở phần A: nhận gợi ý `minutes=5` của Copilot (đề là 120 giây), và dùng `<` thay cho `<=` ở đúng mốc 120.

Lỗi đã gặp ở phần B:

- Quên tham số `problem`, nên hàm không biết lần kiểm này khoẻ hay hỏng, và cứ kiểm là cộng `misses`.
- Gọi `previous.healthy` khi `previous` là `None`. JAVA≈ `NullPointerException`. Kiểm `None` trước, bằng `or`.
- Gán `detail` ở hai nơi, lần gán sau đè mất `"ok"`. Mỗi biến chỉ nên được quyết định ở một chỗ.

## Bài 4: `recovery.py`

Khánh đã duyệt restart. Ngay trước khi làm, `ops` kiểm lại rồi chọn bước tiếp theo:

```python
MAX_BUSY_ANSWERS: Final = 5

# StrEnum NextStep: RESTART="restart", RECOVERED="recovered", GIVE_UP="give_up"


def next_step(*, still_down: bool, busy_answers: int) -> NextStep: ...
```

| `still_down` | `busy_answers` | Kết quả | Vì sao |
|---|---|---|---|
| `False` | 0 | `RECOVERED` | Đã tự sống lại, không cần restart |
| `False` | 5 | `RECOVERED` | Sống rồi thì máy chủ bận hay không cũng kệ |
| `True` | 0 | `RESTART` | Còn chết |
| `True` | 4 | `RESTART` | Mới bận 4 lần, thử tiếp |
| `True` | 5 | `GIVE_UP` | Đã bận đủ 5 lần |

`busy_answers` là số lần máy chủ **đã** trả lời "bận" (đang deploy). Mỗi lần bận, workflow đợi 60 giây rồi hỏi lại hàm này.

1. Hằng số và enum: như `MISSES_BEFORE_DOWN` ở bài 3 và `Playbook` ở bài 2.
2. `next_step()`: hai câu `if` có `return` ngay, rồi một `return` cuối. Thứ tự hai câu `if` quan trọng.

Kiểm: `uv run pytest services/ops/tests/unit/test_recovery.py`, mong đợi `8 passed`.

Lỗi đã gặp: đặt tên `RECOVER` ("hãy phục hồi") thay cho `RECOVERED` ("đã tự khỏi"), nên đổi chỗ hai kết quả. mypy không bắt được,
chỉ test bắt được.
