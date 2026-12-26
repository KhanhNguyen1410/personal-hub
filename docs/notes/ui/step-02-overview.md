# Bước 2: đăng nhập và Tổng quan

Ảnh: `docs/design/shots/step-2/`, đặt cạnh `hub-1.png` (phải), `hub-2.png` (trái), `hub-4.png` (mobile) trong `docs/design/personal-hub-design/screenshots/`.

## Đọc theo thứ tự này

1. `web/src/hub/modules.ts`: `tile` và `Today`, hai thứ một module góp vào trang Tổng quan.
2. `web/src/modules/core/OverviewPage.tsx`, `ServiceTiles.tsx`: ghép các phần, không gọi API của learning hay trading.
3. `web/src/modules/learning/openTasks.ts`, `Today.tsx`: việc hôm nay, đánh dấu xong và hoàn tác.
4. `web/src/hub/approvals/NextDecision.tsx`: yêu cầu cần quyết định.
5. `web/src/hub/time.ts`: ngày theo giờ Việt Nam.

## Đoạn code chính

### 1. Trang Tổng quan không biết module nào có việc
`web/src/modules/core/OverviewPage.tsx:17`

Nó duyệt danh sách module, module nào khai `Today` thì vẽ. JAVA≈: inject `List<TodayProvider>`, Spring gom mọi bean cài interface đó. Mỗi phần tự tải và tự báo lỗi, nên learning chết thì phần duyệt vẫn dùng được.

### 2. Thẻ duyệt không tự đổi dưới tay người bấm
`web/src/hub/approvals/NextDecision.tsx:27`

Cách viết đơn giản nhất là luôn vẽ `open[0]`. Nhưng duyệt xong thì yêu cầu kế tiếp nhảy vào đúng chỗ con trỏ, bấm thừa một cái là duyệt nhầm. Vì vậy thẻ đang hiện được giữ trong state, chỉ đổi khi bấm "Xem yêu cầu tiếp theo".

`setShown` được gọi ngay trong lúc render. React cho phép với state của chính component, miễn là có điều kiện dừng (`shown === null`). Nó bỏ kết quả render dở và render lại ngay, nên không có khung hình rỗng như khi dùng `useEffect`.

### 3. Cập nhật lạc quan (optimistic) và hoàn tác
`web/src/modules/learning/openTasks.ts:82`

Bấm vòng tròn thì sửa cache trước rồi mới gọi server; server từ chối thì sửa ngược lại. Phải `cancelQueries` trước: một lượt tải đang chạy mang dữ liệu cũ, về sau sẽ ghi đè và việc vừa xong lại hiện ra.

Việc đã xong biến mất khỏi cache "việc đang mở", nên trang nhớ riêng nó để còn hoàn tác. Một việc là "xong" khi nó **không còn trong cache**. Không có cờ `done` thứ hai để hai nơi lệch nhau.

### 4. Trả về đúng chỗ cũ
`web/src/modules/learning/openTasks.ts:46`

API nhận "đặt sau thẻ nào" (`after_id`) và từ chối nếu thẻ đó không còn trong cột. Lúc đánh dấu xong, ta nhớ các thẻ đứng trên; lúc hoàn tác, lấy thẻ gần nhất vẫn còn ở cột đó, không còn thẻ nào thì lên đầu cột.

### 5. Đồng hồ gõ mỗi giây mà không render mỗi giây (performance)
`web/src/hub/time.ts:41`

`useDay` lưu **chuỗi ngày** vào state, không lưu thời điểm. React bỏ qua `setState` có giá trị y như cũ, nên trang chỉ render lại lúc qua nửa đêm. Ngược lại, `useNow` lưu số mili giây nên render mỗi giây; chỉ dùng nó ở phần nhỏ cần đếm ngược.

## Dễ sai

- Danh sách việc đọc hết mọi trang (`next_cursor`). Chỉ đọc trang đầu thì việc quá hạn nằm sâu trong cột sẽ không hiện.
- "Hôm nay" luôn theo giờ Việt Nam, giống `BUSINESS_TZ` ở backend. `isOverdue` của bảng việc cũng đã chuyển theo, trước đây nó theo giờ của máy.
- `core/index.ts`, `OverviewPage.tsx` và `hub/modules.ts` import vòng nhau. Chạy được vì `modules` chỉ được đọc lúc render. Đừng đọc nó ở đầu file.
- Ảnh trong khung cao cố định cần `grid-template-rows: minmax(0, 1fr)` (`overview.css`), nếu không ảnh tràn xuống chữ.
- Ảnh là bản WebP thu nhỏ từ `assets/img/` của design bằng `sharp` (450px cho ô dịch vụ, 900px cho đăng nhập): 18–30 KB thay vì 65–99 KB.

## Cố ý khác design

| Design | Hub | Vì sao |
|---|---|---|
| Ô "Email", "Giữ đăng nhập" | "Tên đăng nhập", không có ô chọn | API nhận username và không có tuỳ chọn đó |
| "Kế hoạch tối nay" có giờ, số phút, "Xếp lại" | "Việc hôm nay" có hạn và "Còn N việc" | Chưa có API |
| Ô hỏi trợ lý | Không có | Chưa có API |
| "Xem chi tiết", "Hoàn tác" ở thẻ duyệt | Chi tiết và đếm ngược nằm ngay trên thẻ, có link "Còn N yêu cầu khác" | Quyết định gửi đi rồi thì không rút lại được |
| "42 trên 100 lệnh giấy", "1 đang chạy" | "N vị thế giả lập đang mở", "N chờ duyệt" | Chỉ hiện số có thật |
| Cả hàng là nút | Vòng tròn để đánh dấu, tên việc là link | Mở được việc từ đây |

## Giới hạn đã biết

Phần duyệt chọn trong 50 yêu cầu chờ mới nhất (giới hạn sẵn có của `useApprovals`). Nhiều hơn 50 thì yêu cầu gần hết hạn nhất có thể nằm ngoài.

## Đã làm gì, từng bước

1. Viết test cho ngày, việc hôm nay, thẻ duyệt, ô dịch vụ, trang đăng nhập; chạy thấy đỏ.
2. Thêm `tile` và `Today` vào `HubModule`, viết `time.ts` và `Section`.
3. Viết Tổng quan, việc hôm nay, thẻ duyệt, các ô dịch vụ; làm lại trang đăng nhập.
4. Chuyển "Đăng xuất mọi thiết bị" sang trang Bảo mật; nút này hiện cả khi không đọc được trạng thái 2FA.
5. Chụp ảnh, sửa ảnh ô dịch vụ tràn xuống chữ và lưới ô chưa giãn hết hàng.
6. Thêm e2e đánh dấu xong rồi hoàn tác, chạy trên stack thật.
7. E2e lộ một lỗi có từ trước ở thẻ duyệt: hai tab cùng bấm, tab thua hiện "Đã duyệt qua Hub" trong chốc lát rồi mới đổi thành "Đã được xử lý qua Hub". Viết test tái hiện rồi sửa `ApprovalCard`: còn đang gửi thì chưa kết luận gì.
