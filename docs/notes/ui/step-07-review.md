# UI: những lỗi review tìm ra trước khi merge

Agent `reviewer` đọc cả nhánh và tìm ra 11 lỗi. Cả 11 đã sửa, mỗi lỗi một test đỏ trước. Phần đáng đọc:

## 1. Bấm đúp có thể duyệt một yêu cầu chưa ai đọc

Nút "Xem yêu cầu tiếp theo" biến mất sau cú bấm đầu, thẻ mới hiện ra đúng chỗ đó, và cú bấm thứ hai rơi vào "Duyệt".
`ApprovalCard` giờ không nhận quyết định nào trong 500 ms đầu (`useArrived`). Đặt trong thẻ chứ không trong nút
"tiếp theo", vì thẻ còn hiện ra theo đường khác: danh sách tự tải lại, hoặc chọn một dòng trên điện thoại.

## 2. Suy trạng thái từ query, hay nhớ nó?

`EnginePage` suy "liên kết hỏng" từ `single.isError`. Query lỗi mà chưa có data thì mỗi lần tải lại quay về
`pending`, nên trang tưởng đang tìm và gỡ thẻ đang hiện, kể cả khi người dùng vừa bấm duyệt. Giờ trang **nhớ**
liên kết nào đã hỏng (`broken`), và chỉ quên khi người dùng chọn một dòng hoặc sang liên kết khác.

## 3. Cập nhật cache trước (optimistic) cần đủ bốn bước

1. Huỷ lượt tải đang chạy, vì nó mang dữ liệu đọc trước thay đổi.
2. Sửa cache, chỉ ở cột **đã có** dữ liệu. Ghi vào cột chưa tải được thì một thẻ trông như là tất cả.
3. Gửi cho server.
4. Tải lại, dù thành công hay không.

Bước 4 tải lại đúng số trang đang có trong cache, nên `withTask` và `withoutTask` giữ nguyên cách chia trang.
JAVA≈: giống write-through cache, thêm bước vô hiệu các lượt đọc đang bay.

## 4. `isError` không có nghĩa là không có dữ liệu

React Query giữ `data` cũ khi lượt tải lại bị lỗi. Hai cách dùng sai, cả hai đều đã gặp:

- `if (isError) return <Lỗi/>` gỡ form đang gõ dở (`NotePage`, `TaskPage`).
- `if (data) return <Dữ liệu/>` khẳng định "không có gì chờ" trong khi đã mất kết nối.

Quy tắc: chưa có `data` thì hiện lỗi; có `data` và `isError` thì hiện dữ liệu kèm `StaleNote`.

## 5. Id từ URL không ghép thẳng vào đường dẫn API

`/notes/..%2Ftasks%2F<id>/edit` được trình duyệt rút gọn thành `/tasks/<id>`, và nút "Xoá ghi chú" sẽ xoá một việc.
`pathOf` trong `learning/api.ts` kiểm UUID trước.

## Các lỗi còn lại

- Biểu đồ và thẻ tín hiệu dùng chung một `useNextPending`, nên đường giá luôn là của tín hiệu trên thẻ.
- Gửi quyết định mà mất câu trả lời (502): hỏi lại yêu cầu rồi mới kết luận là hỏng.
- Kết quả quyết định nằm trong vùng `role="status"` có sẵn, và nhận focus của nút vừa mất.
- `apiFetch` có hạn 30 giây; tải tài liệu 10 phút. Hết hạn thì chưa biết server đã làm hay chưa.
- Mất GPU thì ảnh tĩnh của nhân vật hiện lại.

## Bài học về test

Hai test viết lần đầu không chứng minh được gì: một test xanh trên code lỗi vì câu trả lời giả về quá nhanh, một test
đỏ vì lý do khác (query còn đang thử lại). Đã chạy lại cả hai trên code cũ để thấy chúng đỏ đúng chỗ.
