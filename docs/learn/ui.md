# Giao diện mới · Ghi chú học tập

> Viết dần theo từng bước của `docs/plan-ui.md`.

## Bước 1: khung trang

- **Biến CSS (custom property)** sống trong DOM lúc chạy, khác biến Sass bị thay lúc build. Vì vậy SVG dùng được `fill="var(--saffron)"`, còn canvas thì không.
- **`rem`/`px`/`dvh`.** `100dvh` là chiều cao thật của màn hình điện thoại khi thanh địa chỉ co giãn; `100vh` thì dài hơn và che mất chân trang.
- **Component có `children`** (`LearningPage`) thay cho kế thừa. JAVA≈: template method, nhưng phần thay đổi được truyền vào chứ không override.
- **`aria-current="page"`** vừa cho trình đọc màn hình biết trang đang mở, vừa là móc cho CSS. Một nguồn, không cần thêm class `active`.
- **Ảnh chụp không phải test.** Ảnh để người xem so với design; test giữ hành vi (đăng xuất được, không cuộn ngang, phông tải được).

## Bước 2: đăng nhập và Tổng quan

- **Cache theo `queryKey`.** Hai component gọi cùng một key thì chỉ có một request và một bản dữ liệu. Đánh dấu xong một việc, số ở ô Learning đổi theo mà hai bên không biết nhau. JAVA≈: `@Cacheable` cùng key, thêm việc tự báo cho người đang đọc.
- **Optimistic update** gồm bốn bước: huỷ lượt tải dở, sửa cache, gọi server, lỗi thì sửa ngược. Xong thì tải lại để khớp với server.
- **State tối thiểu.** Cái gì tính được từ dữ liệu có sẵn thì đừng lưu thêm. "Đã xong" suy từ cache nên không bao giờ lệch.
- **Giao diện đổi chỗ dưới con trỏ là lỗi**, nhất là với nút không rút lại được. Để người dùng tự bấm sang mục kế.
- **`aria-pressed`** cho nút bật/tắt: tên nút giữ nguyên, trạng thái đọc riêng.

## Bước 3: Learning

- **`useRef` và `useState`.** Ref đổi ngay và không render lại, hợp với cờ khoá. State đổi ở lần render sau, hợp với thứ cần hiện lên. JAVA≈: ref giống một field thường của object.
- **`key` quyết định danh tính.** Cùng cha, cùng `key` thì React giữ component và state của nó. Khác cha thì huỷ và dựng lại, mất cả focus.
- **State ở URL** khi người dùng muốn gửi link, bấm Back hoặc tải lại mà vẫn đúng chỗ.
- **`grid-template-columns: minmax(0, 1fr)`.** `1fr` trần có bề rộng tối thiểu bằng nội dung, nên một chuỗi dài làm tràn cả lưới.
- **Optimistic UI làm giao diện dịch chuyển ngay**, nên phải nghĩ tới cú bấm thứ hai rơi vào đâu.

## Bước 4: Trading

- **`memo` chỉ có tác dụng khi props giữ nguyên tham chiếu.** Object và hàm tạo trong lúc render luôn là cái mới. `useMemo` cho object; hàm `setState` thì vốn đã ổn định.
- **Stale closure:** hàm đăng ký một lần với thư viện ngoài giữ props của lần đầu. Đọc qua `ref.current` để lấy bản mới.
- **State nhỏ nhất:** lưu khoá (giờ của nến) rồi tra dữ liệu, đừng chép dữ liệu vào state. JAVA≈: giữ id, không giữ bản sao của entity.
- **`key` để đặt lại state:** đổi `key` là React bỏ component cũ và dựng cái mới. Gọn hơn `useEffect` xoá từng state.
- **"Không lỗi" khác "đang chạy".** Muốn nói một tiến trình đang sống thì cần dấu hiệu mới gần đây (heartbeat), không phải một cờ.

## Bước 5: Auto engine

- **Search param có kiểu.** `validateSearch` là ranh giới giữa query string và code. Bên trong chỉ thấy kiểu đã khai báo.
- **Cache là ảnh chụp cũ.** Không thấy trong cache thì hỏi nguồn thật rồi mới kết luận.
- **`enabled` thay cho `if` quanh hook.** Hook phải gọi đủ và đúng thứ tự ở mọi lần render, vì React nhận ra state theo thứ tự gọi.
- **Retry chỉ dành cho lỗi tạm thời.** Lỗi 4xx thử lại vẫn hỏng, chỉ làm người dùng chờ.
- **`position: sticky`** giữ phần chi tiết trước mắt khi cuộn danh sách, không cần JavaScript. Trong grid phải có `align-items: start`, nếu không ô cao bằng cả hàng và không còn chỗ để dính.

## Bước 6: Landing

- **Island:** trang là HTML tĩnh, chỉ vài ô có JavaScript. `client:idle` và `client:visible` quyết định lúc nào ô đó "sống" (hydrate).
- **`import()` động** tách `three` thành file riêng. Người không cần thì không tải.
- **Dọn dẹp của `useEffect`** phải tính cả trường hợp việc bất đồng bộ chưa xong.
- **Tài nguyên GPU nằm ngoài tầm GC.** Tạo thì phải `dispose()`.
- **Vòng vẽ:** `requestAnimationFrame` chạy theo nhịp màn hình; tự dừng khi không ai nhìn.
