# Python: cây exception · Ghi chú học tập

> Bài tập P7 Task 3: `services/ops/src/ops/domain/errors.py`. Ví dụ dưới đây lấy từ `learning`.

## Bước 1: lỗi gốc của service

```python
class LearningError(Exception):
    """Base of all `learning` errors."""
```

- **Việc của bước này:** tạo một cha chung, để nơi khác bắt được mọi lỗi của service bằng một `except`.
- **`class A(B)`** là kế thừa. JAVA≈: `class A extends B`.
- **Kế thừa `Exception`**, không phải `BaseException`: `BaseException` còn gồm `KeyboardInterrupt` (Ctrl+C).
  JAVA≈: `RuntimeException`; Python không có checked exception.

## Bước 2: các lỗi con

```python
class InvalidCursor(LearningError):  # noqa: N818
    """A paging cursor is not one this service produced."""
```

- **Việc của bước này:** mỗi tình huống một kiểu, nơi gọi phân biệt bằng kiểu chứ không đọc message.
- **Thân class chỉ có docstring là đủ**, không cần `pass`. Constructor nhận message đã có sẵn từ `Exception`.
- **`# noqa: N818`** tắt đúng một luật của ruff ở đúng dòng đó (luật muốn tên kết thúc bằng `Error`).

## Bước 3: kiểm tra

`uv run pytest services/ops/tests/unit/test_playbooks.py` vẫn đỏ, nhưng dòng lỗi phải **đổi**: từ thiếu tên trong `errors`
sang thiếu tên trong `playbooks`. Lỗi đổi chỗ nghĩa là bước này đã xong.

## Review bài 1

- **Đạt:** ba lỗi con kế thừa `OpsError`, thân class chỉ có docstring, test đổi lỗi sang `playbooks`.
- **Cần thêm:** `# noqa: N818` ở ba lỗi con, rồi `make format` để sửa số dòng trống (hai dòng giữa các class).

## Bài 2: `playbooks.py`, biến chữ thành kiểu đã kiểm

Việc của bài: `allow()` nhận ba chuỗi. Hợp lệ thì trả `PlaybookRequest`, sai thì ném đúng loại lỗi của bài 1.

1. **`StrEnum`** liệt kê giá trị được phép. JAVA≈: `enum` có field `value`. Tra bằng `Decision("approve")`; giá trị lạ thì
   Python ném `ValueError`. JAVA≈: `valueOf` ném `IllegalArgumentException`.
2. **`@dataclass`** gom ba giá trị đã kiểm. JAVA≈: `record`.
3. **`allow()`** đổi từng chuỗi, và đổi `ValueError` thành lỗi của `ops` bằng `raise ... from err`.
   JAVA≈: `throw new MyException(msg, cause)`.

## Review bài 2

- **Đạt:** `20 passed`, mypy sạch. Ba khối `try` tách riêng nên biết chính xác giá trị nào sai; gộp một khối thì cả ba đều chỉ là
  `ValueError`.
- **Lỗi đã gặp: `IndentationError`.** Dòng đầu của hàm quyết định mức thụt, nên thừa một dấu cách ở docstring thì dòng `try` bên
  dưới bị báo. Tìm lỗi ở các dòng phía trên dòng được báo.
- **Lỗi đã gặp: thiếu import ở nhánh lỗi.** Python chỉ tra tên lúc chạy tới `raise`, nên test với đầu vào đúng vẫn xanh. Test nhánh
  lỗi và `make lint` mới bắt được.
- **TRY003:** ruff không cho viết message dài ngay trong `raise`. Repo gán ra biến trước: `message = f"..."` rồi
  `raise PlaybookNotAllowed(message) from err`.
