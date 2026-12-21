# ADR-008: Lưu file upload trên volume, nhận byte thô

- Trạng thái: chấp nhận (2026-12-19, theo plan P2 Task 5)

## Quyết định

- **Byte của file nằm trên đĩa (volume `learning_files`, `/data/documents`), bản ghi nằm ở Postgres** (`learning.documents`).
  Postgres không giữ file: backup và RAM nhẹ hơn, và có thể đổi sang object storage sau bằng cách viết lại một adapter
  của port `Storage`.
- **Khoá lưu trữ là `id.hex` (32 ký tự hex), không bao giờ lấy từ tên file.** `LocalStorage` từ chối khoá không khớp
  `^[0-9a-f]{32}$`, nên không có path traversal dù tên file là `../../etc/passwd`.
- **Upload là byte thô, đọc bằng `request.stream()`, không multipart.** Multipart cần `python-multipart` và chép cả file
  ra đĩa tạm trước khi handler kịp kiểm cỡ. `Content-Length` quá giới hạn thì từ chối ngay (413); vẫn đếm byte thật vì
  header có thể sai hoặc vắng (chunked).
- **Ghi nguyên tử:** `root/.<key>.part` → `fsync` → `os.replace`. Mọi lỗi, kể cả `CancelledError`, xoá `.part`.
- **Thứ tự để lỗi chỉ sinh file mồ côi, không sinh dòng chết:** upload ghi file trước rồi thêm dòng (DB lỗi thì xoá
  file); xoá dòng trước rồi xoá file (file lỗi thì log `document_file_orphaned`, vẫn 204).
- **Không giới hạn loại file.** Luôn trả `Content-Disposition: attachment` với `filename="document"` cố định và tên thật ở
  `filename*` đã percent-encode; gateway đã gửi `nosniff` và CSP `default-src 'none'`, nên HTML hay SVG độc không chạy
  trong origin của Hub. `content_type` suy từ phần mở rộng bằng bảng built-in, không tin `Content-Type` của client.

## Hệ quả

- Volume `learning_files` chưa có backup cho tới P6 (đã ghi vào `docs/runbooks/before-going-live.md`).
- File mồ côi có thể tồn tại sau lỗi giữa hai bước xoá; chưa có job dọn (chấp nhận ở quy mô một người dùng).
- Một lần ngắt đúng lúc đang mở `.part` có thể để lại file `.part` (cửa sổ micro giây). `LocalStorage` xoá mọi `.<32 hex>.part` lúc khởi động
  (2026-12-21); cách này chỉ đúng khi một tiến trình `learning` dùng thư mục. Chạy nhiều bản chung volume thì phải bỏ bước dọn này
  hoặc thêm khoá.
