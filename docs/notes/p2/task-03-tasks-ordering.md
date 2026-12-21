# P2 Task 3: task kanban và phân trang

## Quyết định
- **`NewTask` và `TaskChanges` nằm ở `domain/tasks.py`**, không ở `application/tasks.py` như plan: `ports.py`
  cần chúng, mà `application/tasks.py` cần `ports.py`, nên đặt ở application tạo vòng import. Chúng là dữ liệu
  thuần, hợp với domain.
- **Một advisory lock cho mọi thay đổi thứ tự** (`pg_advisory_xact_lock`): hai lần kéo đồng thời không thể chọn
  cùng một vị trí. Đổi lại mọi lần kéo xếp hàng; với một người dùng thì không đáng kể.
- **Khe `GAP = 65 536`**: chèn giữa hai thẻ ghi một dòng. Hết khe (khoảng 16 lần chèn liền vào cùng một chỗ) thì đánh
  số lại cả cột bằng một `UPDATE ... FROM (row_number())`, rồi tính lại đúng một lần.
- **`UNIQUE (status, position)` là `DEFERRABLE INITIALLY IMMEDIATE`**: nếu không, câu `UPDATE` đánh số lại sẽ đụng chính nó.
- **Kéo thẻ không tăng `version`**; PUT thì tăng. Nhờ vậy form đang mở ở tab khác vẫn lưu được sau khi thẻ bị kéo.
- Cursor là base64url của `"<khoá>|<uuid>"`, chỉ nhận dạng UUID chuẩn; lỗi nào cũng là `InvalidCursor` (400).

## Giới hạn
- Vị trí là `bigint`; chèn lên đầu cột lùi `GAP` mỗi lần, cần ~10^14 lần mới tràn. Không kiểm.
- Cursor không ký: ai cũng làm giả được cursor hợp lệ về hình thức, nhưng nó chỉ chọn điểm bắt đầu một danh sách
  mà họ đã được phép đọc.
- Test surrogate đơn lẻ (`\ud800`) phải gửi JSON thô: httpx không mã hoá được nó.

## Đỏ trước, xanh sau
- Unit: `ModuleNotFoundError` cho `ordering`, `paging`, `application.paging`, `ImportError: InvalidText` (đã viết test trước code).
- Integration viết trước code nhưng chưa chạy ở trạng thái đỏ riêng lẻ: chạy lần đầu cùng lúc với code xong
  (1 fail do test gửi surrogate, sửa ở test).
- `delete` lấy `TASK_ORDER_LOCK` như `move`: không thì DELETE chen giữa kiểm tồn tại và UPDATE làm `move` trả 500 thay vì 404 (review P2; test `test_move_racing_a_delete_is_200_or_404_never_500`).
