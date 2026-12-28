# Bước 5: Auto engine

Ảnh: `docs/design/shots/step-5/`, đặt cạnh `hub-4.png` (hình trái) trong `docs/design/personal-hub-design/screenshots/`. Chỉ so khung, danh sách và thẻ duyệt.

## Đọc theo thứ tự này

Tất cả nằm trong `web/src/hub/approvals/`, trừ file đầu.

1. `web/src/router.tsx`: route `/engine` và chuyển hướng từ `/approvals`.
2. `EnginePage.tsx`: chọn yêu cầu nào đang mở, rồi ghép danh sách với chi tiết.
3. `state.ts`: ba hàm thuần, từ dữ liệu API ra trạng thái, giờ và thứ tự.
4. `RequestList.tsx`, `RequestDetail.tsx`, `Details.tsx`: chỉ hiển thị.
5. `ApprovalCard.tsx`: đếm ngược, hai nút và 409. Có từ trước, chỉ thêm `heading={null}`.

## Đoạn code chính

### 1. Lựa chọn nằm ở URL
`router.tsx:46`

`?approval=<id>` cho biết yêu cầu đang mở, nên Back, tải lại và gửi link đều đúng chỗ. `validateSearch` là nơi biến query string thành object có kiểu. JAVA≈: `@RequestParam` kèm converter. Router tự đọc `?approval=12` thành số, nên phải đổi lại bằng `String()`.

### 2. Không có trong danh sách chưa phải là không tồn tại
`EnginePage.tsx:18`

Chuông và danh sách đều hỏi lại mỗi 30 giây nhưng lệch nhịp. Bấm vào thông báo vừa tới thì danh sách trong cache có thể còn cũ. Vì vậy trang hỏi thẳng `GET /approvals/{id}`, chỉ báo "Không mở được" khi câu trả lời là không có.

`enabled` của `useQuery` tắt mở được request này. Hook thì luôn phải gọi (React không cho gọi hook trong `if`), nên điều kiện đưa vào tham số.

### 3. Ghim yêu cầu mặc định
`EnginePage.tsx:24`

URL chưa có id thì mở yêu cầu đầu danh sách, và **nhớ id đó**. Duyệt xong, nó tụt xuống dưới các yêu cầu còn chờ. Nếu luôn mở `items[0]` thì yêu cầu kế nhảy vào đúng dưới con trỏ, cú bấm thừa sẽ duyệt nhầm.

### 4. Retry có chọn lọc
`api.ts:90`

TanStack Query mặc định thử lại 3 lần, chờ 1, 2, 4 giây. Với 404 thì đó là 7 giây chờ vô ích. Hàm `retry` chỉ thử lại khi lỗi mạng hoặc 5xx. JAVA≈: `retryExceptions` và `ignoreExceptions` của Resilience4j.

### 5. JSON tự do, hiện thế nào cũng không vỡ
`Details.tsx:19`

`details` do từng workflow gửi. Trường quen có nhãn tiếng Việt, trường lạ giữ nguyên tên. Mảng chuỗi nối bằng dấu phẩy, thứ lồng nhau in ra JSON. React không vẽ được object, đưa thẳng vào JSX là trang trắng.

## Dễ sai

- Id lấy từ URL là dữ liệu người dùng. Phải khớp mẫu UUID rồi mới ghép vào đường dẫn API: `?approval=.` ghép thẳng sẽ gọi nhầm endpoint danh sách và nhận về dữ liệu sai kiểu.
- `status = pending` mà quá hạn thì coi là hết hạn, dù core chưa kịp đóng (`stateOf`).
- Mốc thứ hai chỉ ghi "Quyết định", không ghi "Đã duyệt". Thẻ bên dưới mới biết chính bạn duyệt hay bên khác nhanh hơn.
- `Link` cuộn trang lên đầu sau mỗi lần chuyển. Danh sách dài thì phải tắt bằng `resetScroll={false}`.
- Workflow thêm trường mới vào `_approval_spec` thì thêm nhãn trong `Details.tsx`. Quên thì trang vẫn chạy, chỉ hiện tên tiếng Anh.

## Cố ý khác design

| Design | Hub | Vì sao |
|---|---|---|
| Danh sách quy trình | Danh sách yêu cầu duyệt | Chưa có API đọc workflow Temporal |
| Sáu bước, có thời gian từng bước | Hai mốc: tạo yêu cầu, quyết định | Chỉ hai mốc này có dữ liệu |
| Nút "Chạy quy trình" | Không có | Chưa có API |
| "Hoàn tác quyết định" | Không có | Quyết định đã gửi cho workflow |
| "Duyệt trên Telegram cũng được" | Không có | Hub không biết bot Telegram có đang chạy không |
| Khối lệnh SQL nền tối | Bảng tên và giá trị | `details` là các trường, không phải đoạn code |
| Điện thoại: danh sách rồi chi tiết, xếp dọc | Hoặc danh sách, hoặc chi tiết | Tới 50 dòng, chi tiết sẽ nằm quá xa. Giống trang Ghi chú |

## Đã làm gì, từng bước

1. Đổi test trang Duyệt sang `/engine`, thêm test mới; chạy thấy 28 test đỏ vì chưa có route.
2. Viết `state.ts`, rồi danh sách, chi tiết và trang; chuyển hướng `/approvals`; chuông mở đúng yêu cầu.
3. Phá code ba chỗ (luôn mở `items[0]`, không hỏi theo id, bỏ kiểm UUID): lần nào test tương ứng cũng đỏ.
4. Chụp ảnh, thu hẹp cột nhãn trên điện thoại vì ngày bị ngắt dòng.
5. Chạy e2e trên stack thật, thêm một test cho điện thoại.
