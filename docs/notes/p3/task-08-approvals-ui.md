# P3 Task 8: FE trang Duyệt và chuông thông báo

## Cách chạy
1. `make build`, `make up profile="web learning engine"`; có task quá hạn → `make morning-plan`.
2. Hub: chuông góc phải có số chưa đọc; menu "Duyệt" có số đang chờ (poll 30 s, dừng khi tab ẩn).
3. `/hub/approvals`: thẻ chờ có đồng hồ đếm ngược và hai nút; bấm → hai nút khoá tới khi có kết quả.
4. Ảnh: `img/task-08-approvals.png` (sau khi duyệt: "Đã duyệt qua Hub", thẻ hết hạn "Đã hết hạn").

## Lệch so với plan
- Test nằm ở `web/tests/approvals/` và `web/tests/NotificationBell.test.tsx` theo quy ước sẵn có của repo
  (mọi test FE ở `web/tests/`), không cạnh file nguồn.
- Trang Duyệt là trang của shell (`/hub/approvals` trong `router.tsx`), không phải module trong `src/modules/`:
  không có service nào trong registry sở hữu nó. Menu "Duyệt" là `nav "Hub"` riêng, trên menu registry.
- Trang liệt kê mọi trạng thái (50 mới nhất, thẻ chờ lên đầu); menu đếm riêng `status=pending`.

## Chỗ dễ sai
- `serve()` trong `tests/helpers.tsx` trả mặc định notifications/approvals rỗng: shell gọi chúng trên mọi trang.
- 409 `approval-already-decided` đọc lại approval để biết kênh thắng ("Đã được xử lý qua Telegram"); 409
  `approval-expired` → "Đã hết hạn". Không có `role="alert"` cho 409; chỉ lỗi khác mới hiện alert.
- Thẻ còn `pending` nhưng đã quá `expires_at` (workflow chưa kịp `expire`) hiện "Đã hết hạn", không nút.
