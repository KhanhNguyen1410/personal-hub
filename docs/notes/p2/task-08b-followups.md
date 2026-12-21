# P2: làm nốt các việc đọng lại sau Task 8

## Quyết định
- **`refresh` thử lại khi 429, không khi lỗi khác.** Gateway từ chối trước khi request tới `core`, nên cookie refresh chưa bị xoay và gọi lại bằng chính nó là an toàn.
  Chờ `Retry-After` (mặc định 1 s, trần 5 s), tối đa 3 lần; hết lượt vẫn 429 thì mới coi là mất phiên. 401 vẫn mất phiên ngay.
- **Gateway 96 MiB, sửa cả spec §8.** Đo thật: 63,26 MiB sau e2e, trần cũ 64 MiB chỉ còn dư 0,7 MiB (OOM-kill chỉ là chuyện thời gian). Spec là nguồn
  sự thật nên đã hỏi Khánh trước (đề xuất được duyệt); tổng ngân sách RAM vẫn ≈ 3.5 GB.
- **Không đổi khoá ký sang 0600.** Khánh đã chốt ngày 19/12: container chạy uid 10001, chủ file trên host là uid khác, 0600 làm container không đọc được khoá.
  Việc đổi nằm ở `docs/runbooks/before-going-live.md`.
- **Không thêm `filename*`:** đã có từ Task 5 và có test. Ghi chú cũ nói "chỉ có `filename=\"document\"`" là sai và đã được sửa.
- **File mồ côi để P6**: chỉ xảy ra khi xoá dòng xong mà xoá file lỗi, có log `document_file_kept`; công cụ dọn cần biết backup trông thế nào.

## Chỗ dễ sai (đã gặp)
- **Tin ghi chú thay vì code.** Hai trong ba mục "nên làm" của tôi (đổi 0600, thêm `filename*`) đã được giải quyết hoặc đã bị quyết định khác; chỉ phát hiện khi mở code
  và `task-15-review.md`. Trước khi đề xuất sửa một thứ, đọc code và quyết định trước đó.
- **429 không phải 401.** Cùng là "request bị từ chối" nhưng 429 có thể thử lại, 401 thì không; gộp chung làm người dùng bị đăng xuất oan.

## Giới hạn
- Thử lại dùng `setTimeout` thật nên test mất ~1–2 s; không dùng fake timers vì msw cũng dùng timer.
- Chờ tối đa ~10 s (hai lần chờ 5 s) khi `Retry-After` lớn; trong lúc đó trang hiện "Đang tải". Chưa có thông báo riêng cho tình huống này.

## Đỏ trước, xanh sau
- `session.test.ts`: `AssertionError: expected false to be true`, `expected 1 to be 3`; sau khi code: 13 passed.
