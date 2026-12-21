# P2 Task 6: FE kanban và menu con

## Quyết định
- **Menu con là thay đổi chung của shell**, không nhắc `learning`: service `available` có ≥ 2 mục thì dưới link tiêu đề có
  `<ul aria-label="<tiêu đề>">`. Link tiêu đề vẫn trỏ tới mục đầu, nên cả "Học tập" và "Kanban" cùng sáng khi đang ở Kanban.
- **File thêm ngoài plan:** `board.ts` (khoá cache, cột, `isOverdue`, dựng lại cột quanh một danh sách) và `drop.ts`
  (`dropCard`: cập nhật cache trước rồi gọi `moveTask`). Tách ra để `KanbanPage.tsx` chỉ còn lo hiển thị và để test được logic
  thả thẻ mà không cần kéo thật.
- **Cập nhật cache kiểu optimistic**: thẻ nhảy sang chỗ mới ngay; server từ chối thì `invalidateQueries` cả cột nguồn và đích và
  hiện `role="alert"`. Sau khi cập nhật cục bộ, mỗi cột gộp về một trang (giữ `next_cursor` của trang cuối) để chèn đúng chỗ.
- **`afterIdAt` nhận `index` theo kết quả thư viện kéo thả** (vị trí cuối cùng trong cột đích sau khi thẻ đã được nhấc ra),
  nên phải bỏ thẻ đang kéo ra khỏi danh sách trước khi lấy phần tử `index - 1`.
- **Trang sửa giữ bản nháp riêng**, lưu `version` đã tải. Chỉ điền form một lần; tải lại nền không ghi đè chữ đang gõ.
  409 giữ nguyên bản nháp và hiện nút "Xem bản mới"; chỉ khi bấm mới thay nội dung form.
- `403 insufficient-scope` có một câu riêng ở cả thêm task, lưu, xoá (`errorText` trong `board.ts`).

## Chỗ dễ sai (đã gặp)
- **`@hello-pangea/dnd` từ chối kéo từ mọi thẻ `<button>`**, kể cả khi chính nó là tay cầm: Space không làm gì cả. Test jsdom không
  thấy được (nó gọi thẳng `onDragEnd`), chỉ Chromium thật mới lộ. Sửa bằng `disableInteractiveElementBlocking` trên `Draggable`.
  Đây là lý do plan Bước 3 bắt buộc xem bằng trình duyệt thật.
- Biome cấm `aria-label` trên `<span>` và `role="region"` thừa trên `<section>`: tay cầm là `<button>`, cột là `<section aria-labelledby>`.

## Giới hạn
- Chưa có test e2e Playwright cho kéo thả (thuộc Task 8); phép thử thật ở Task 6 là một kịch bản Chromium chạy tay, kết quả ở `progress.md`.
- Kéo chuột thả vào "nửa dưới" của thẻ đầu cột đích vẫn có thể xếp lên đầu: vị trí do thư viện tính theo hình học, không do mã của ta.
- Trang sửa chưa có nút "Quay lại bảng"; người dùng dùng menu con "Kanban".

## Đỏ trước, xanh sau
- `npm run test -w web`: `FAIL tests/learning/ordering.test.ts` (`Failed to resolve import ".../ordering"`), `Unable to find role="list" and name "Học tập"`,
  `expected [ 'core' ] to include 'learning'`, `Unable to find role="region" and name "Cần làm"`; 7/7 TaskPage và 10/10 Kanban đỏ. Sau khi code: 51 passed.
