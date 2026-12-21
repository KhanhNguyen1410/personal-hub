# P2 Task 5: tài liệu và Storage

## Quyết định
- Xem ADR-008 cho lý do lớn (byte thô thay multipart, khoá `id.hex`, thứ tự ghi/xoá, `attachment`).
- **`Storage.open` là `async def` trả về async iterator**: `await storage.open(key)` ném `StoredFileMissing` *trước* khi
  router tạo `StreamingResponse`. Nếu mở file bên trong generator thì lỗi xảy ra sau khi header 200 đã gửi đi và client chỉ
  thấy body bị cắt.
- **Dọn `.part` bằng `unlink` đồng bộ** trong `except BaseException`: một `await` trong lúc task đang bị huỷ có thể bị huỷ tiếp.
- **Tên file chỉ để hiển thị.** `clean_file_name` cắt phần thư mục (`/` và `\`), từ chối `.`/`..`, ký tự điều khiển, > 255.
  `filename=` cố định là `document` để mọi client cũ vẫn tải được; tên thật ở `filename*`.
- **`content_type` suy từ phần mở rộng** bằng `mimetypes.MimeTypes()` (bảng built-in, không đọc `/etc/mime.types`), nên cùng
  một kết quả trên máy dev, CI và container.
- **Rename không đổi `content_type`** dù đổi phần mở rộng: loại file là thuộc tính của byte đã upload.
- Lỗi mất file trả 500 `stored-file-missing` với thông điệp cố định, không lộ đường dẫn.

## Giới hạn
- Cửa sổ rất nhỏ: nếu task bị huỷ đúng lúc `to_thread(open)` đang chạy, file `.part` có thể được tạo sau lần `unlink`
  và nằm lại. Đã xử lý ngày 2026-12-21: `LocalStorage.__init__` xoá `.part` còn sót lúc khởi động (giả định một tiến trình, ADR-008).
- File mồ côi (xoá file lỗi sau khi đã xoá dòng) chỉ được log `document_file_orphaned`, chưa có công cụ dọn.
- Giới hạn 20 MiB đặt ở ứng dụng; gateway (Traefik) không đặt giới hạn body riêng.
- Nhánh `ClientDisconnect` → 400: đã có test integration nói chuyện ASGI trực tiếp (một khối body rồi `http.disconnect`) từ 2026-12-21;
  qua gateway thật không thấy được vì client đã đi.

## Đỏ trước, xanh sau
- Unit: `ModuleNotFoundError: learning.adapters.storage`. Integration viết trước, chưa chạy đỏ riêng lẻ (như Task 3, 4).
- Đổi tên tài liệu không đổi `content_type` (giữ theo tên lúc upload); chấp nhận được, ghi lại sau review P2.
