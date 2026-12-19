# P2 Task 4: note markdown

## Quyết định
- **`body` giữ nguyên từng ký tự** ngoài đổi CRLF → LF: không NFC, không trim (`clean_markdown`); khoảng trắng cuối dòng
  và tab có nghĩa trong markdown và khối code. Chỉ `title` đi qua `clean_line`.
- **Danh sách trả `NoteSummary` (không `body`)**: truy vấn chỉ chọn cột nhẹ, nên note 200 KB không làm nặng trang.
- **Phân trang theo `(updated_at, id)` giảm dần**; `id` phá hoà khi nhiều note cùng `updated_at`. Cursor dùng lại
  `parse_timestamp` (bắt buộc có timezone).
- **PUT tăng `version` và đổi `updated_at`**, nên note vừa sửa nhảy lên đầu danh sách; lệch `version` là 409.
- BE không lọc HTML (`<script>` lưu nguyên); FE (Task 7) phải render markdown an toàn.

## Giới hạn
- `BODY_MAX = 200_000` ký tự, không phải byte; Postgres `text` không giới hạn nên không có lỗi tầng DB.
- Khoá phân trang `updated_at` có độ chính xác micro giây (Postgres); Python `datetime` cũng micro giây nên khứ hồi cursor khớp.

## Đỏ trước, xanh sau
- Unit: `ModuleNotFoundError: learning.domain.notes`. Integration viết trước code, chưa chạy đỏ riêng lẻ (như Task 3).
