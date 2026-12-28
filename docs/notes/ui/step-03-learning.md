# Bước 3: Learning

Ảnh: `docs/design/shots/step-3/`, đặt cạnh `hub-2.png` (phải) và `hub-3.png` (trái) trong `docs/design/personal-hub-design/screenshots/`.

## Đọc theo thứ tự này

1. `web/src/modules/learning/drop.ts`: chuyển thẻ, một đường duy nhất cho cả kéo thả lẫn nút bấm.
2. `web/src/modules/learning/KanbanPage.tsx`: bảng, thẻ, khoá bấm đúp, giữ focus.
3. `web/src/modules/learning/NotesPage.tsx`, `NoteView.tsx`: danh sách và bài đọc.
4. `web/src/modules/learning/NotePage.tsx`: trình soạn, logic giữ nguyên, chỉ chuyển sang `/edit`.
5. `web/src/modules/learning/DocumentsPage.tsx`: chỉ thay giao diện.

## Đoạn code chính

### 1. Kéo thả và nút bấm dùng chung một hàm
`web/src/modules/learning/drop.ts:38`

`dropCard` chỉ dịch kết quả của thư viện kéo thả thành một `Move`, rồi gọi `moveCard`. Nút "Bắt đầu" và "Xong" cũng gọi `moveCard`. Sửa cache, gọi server, tải lại khi lỗi chỉ viết một lần. JAVA≈: hai controller cùng gọi một service.

### 2. Bấm đúp không được chuyển nhầm thẻ bên dưới
`web/src/modules/learning/KanbanPage.tsx:179`

Thẻ rời cột ngay khi bấm, thẻ dưới trượt lên đúng chỗ con trỏ. Cú bấm thứ hai của một lần bấm đúp vì thế rơi vào **thẻ khác**; khoá từng nút không chặn được. Nên khoá cả bảng, tới khi server trả lời và ít nhất 400 ms.

`busy` là `useRef`, không phải `useState`: ref đổi giá trị ngay, còn state chỉ đổi ở lần render sau, trong khi cú bấm thứ hai có thể tới trước đó.

### 3. Focus đi theo thẻ
`web/src/modules/learning/KanbanPage.tsx:64`

React giữ lại component khi `key` giống nhau **trong cùng một cha**. Sang cột khác là cha khác, nên thẻ cũ bị huỷ và focus rơi về `<body>`. Trang ghi id của thẻ vừa bấm vào `landing`; thẻ mới dựng lên thấy đúng id của mình thì nhận focus.

### 4. Trang đọc và trình soạn dùng chung cache
`web/src/modules/learning/useNote.ts:7`

Cùng `queryKey` nên bấm "Sửa" là có nội dung ngay, không phải tải lại. Trình soạn chỉ chép dữ liệu vào bản nháp **một lần** lúc dựng, nên lượt tải ngầm về sau không ghi đè chữ đang gõ. Nếu bản trong cache đã cũ, server trả `version-conflict` khi lưu, đường xử lý đó có sẵn.

### 5. Địa chỉ là state
`web/src/modules/learning/NotesPage.tsx:62`

Ghi chú đang mở nằm trong URL, không nằm trong `useState`. Nhờ vậy mở thẳng link, nút Back và tải lại trang đều đúng mà không viết gì thêm. Màn hẹp chỉ hiện danh sách hoặc bài đọc, bằng CSS dựa trên `data-reading`.

## Dễ sai

- Số ở đầu cột chỉ đúng khi đã tải hết trang. Còn trang chưa tải thì hiện `50+`.
- Đừng thêm `rehype-raw` vào `NoteBody.tsx:4`: HTML trong ghi chú sẽ thành DOM thật.
- `<Link className="button">` cần quy tắc `a.button` riêng ở `base.css`, nếu không màu chữ khi rê chuột của link đè lên nút.
- Ô chọn tệp thật bị ẩn nhưng vẫn nhận focus, nên viền focus vẽ lên nhãn bằng `:has()` (`learning.css:272`).
- `overflow-wrap: anywhere` khác `break-word`: nó cũng thu nhỏ bề rộng tối thiểu, nên tiêu đề 200 ký tự liền nhau không đẩy rộng cột grid.

## Cố ý khác design

| Design | Hub | Vì sao |
|---|---|---|
| Lọc theo nhãn, thanh "3/8 bước" | Không có, thẻ hiện hạn | Chưa có API |
| Khung "Hỏi ghi chú" | Không có, bài đọc rộng hơn | Chưa có API |
| "Thêm việc" tạo ngay thẻ "Việc mới" | Đưa con trỏ tới ô nhập | Không tạo việc không tên |
| Không có tay cầm | Có `⠿` trên mỗi thẻ | Giữ kéo thả bằng chuột và bàn phím |
| Chưa vẽ nút sửa ghi chú | Nút "Sửa" cạnh tiêu đề | Cần đường vào trình soạn |
| Chỉ hai tab | Có thêm Tài liệu | Chức năng đang có |

## Đổi hành vi

- `/learning/notes/<id>` giờ là trang đọc; sửa ở `/learning/notes/<id>/edit`. Lưu ghi chú mới xong thì mở trang đọc.
- Chữ "task" trên giao diện đổi thành "việc".

## Đã làm gì, từng bước

1. Viết test cho nút chuyển cột, bấm đúp, lỗi khi chuyển, số lượng, ghi chú và ngày; chạy thấy đỏ.
2. Tách `moveCard` khỏi `dropCard`, thêm nút trên thẻ, khoá bấm đúp và giữ focus.
3. Tách trang đọc khỏi trình soạn, đưa phần Markdown vào `NoteBody`.
4. Thay giao diện trang việc và Tài liệu; mỗi trang có đủ trạng thái đang tải, lỗi, rỗng.
5. Chụp ảnh, sửa tiêu đề nhảy vài pixel giữa các trang và nút bị khuất ở bảng Tài liệu trên điện thoại.
6. Thêm e2e cho bấm đúp và tiêu đề 200 ký tự ở 390px, chạy trên stack thật.
