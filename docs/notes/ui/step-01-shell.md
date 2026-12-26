# Bước 1: token, phông, thanh bên

Ảnh: `docs/design/shots/step-1/`, đặt cạnh `docs/design/personal-hub-design/screenshots/hub-1.png` (trái) và `hub-4.png` (hàng menu mobile). Chụp lại: `make web-shots`.

## Đọc theo thứ tự này

1. `web/src/styles/tokens.css`: màu và phông, chỗ duy nhất đặt tên màu.
2. `web/src/hub/shell/ShellLayout.tsx`: khung trang gồm thanh bên và nội dung.
3. `web/src/hub/registry/Menu.tsx`, `paths.ts`, `ServiceTabs.tsx`: menu và tab dựng từ registry.
4. `web/src/modules/learning/LearningPage.tsx`: một trang ghép tiêu đề và tab ra sao.
5. `web/visual/hub.ts`: giả API để chụp ảnh.

## Đoạn code chính

### 1. Shell không biết tên module nào
`web/src/hub/modules.ts:11` và `toneOf` trong `Menu.tsx`

Mỗi module tự khai `tone` (màu icon) trong `index.ts` của nó. Menu tra theo tên service, không có thì dùng màu `neutral`. Thêm service mới vẫn chỉ là thêm một thư mục (mục tiêu G1). `JAVA≈` interface có `default method`: module không khai thì có sẵn giá trị mặc định.

### 2. Mục nào đang mở
`web/src/hub/registry/paths.ts:11` (`ownsPath`)

`Link` của TanStack Router tự đánh dấu khi URL khớp đích của nó. Nhưng "Learning" trỏ `/learning/tasks`, nên khi mở `/learning/notes` nó không sáng. Ta tự tính: URL thuộc service nếu nằm dưới `/learning` hoặc dưới một đường dẫn trong manifest. Phải so cả dấu `/`, nếu không service `dem` nhận nhầm trang của `demo`.

### 3. Chỉ render lại khi cần (performance)
`web/src/hub/registry/Menu.tsx:44`

`useRouterState({ select })` đăng ký nghe trạng thái router. Không có `select` thì component render lại với **mọi** thay đổi của router, kể cả "đang tải". Có `select` thì React Query/Router so kết quả cũ và mới, giống nhau thì bỏ qua. Quy tắc chung: đăng ký vào phần nhỏ nhất mà component dùng.

### 4. CSS dễ ghi đè
`web/src/styles/base.css:47`

`:where(button:not([class]))` có độ ưu tiên 0. Nút trần ở các trang chưa làm lại vẫn có kiểu mới, còn class nào cũng thắng được nó. Viết `button { ... }` thì mỗi nút đặc biệt phải ghi đè nhiều hơn.

### 5. Phông và CSP
`web/vite.config.ts:10`

CSP của Hub chỉ cho tải từ chính nó. Hai cái bẫy: Google Fonts bị chặn, và Vite mặc định nhúng file dưới 4 KB thành `data:`, cũng bị chặn. Phông nằm trong gói `@fontsource/*`, `assetsInlineLimit: 0` tắt việc nhúng. Test ở `web/e2e/shell.spec.ts` chạy qua gateway thật nên CSP cũng là thật.

## Dễ sai

- `overflow-y: auto` chỉ đặt ở `.sidebar__nav`. Đặt lên cả `.sidebar` thì bảng thông báo bị cắt.
- Canvas biểu đồ không đọc được biến CSS: đổi màu ở `tokens.css` thì sửa cả `CandleChart.tsx`.
- Bỏ giao diện tối phải bỏ luôn bảng màu tối của biểu đồ, nếu không máy để chế độ tối sẽ vẽ chữ sáng trên nền trắng.
- Dữ liệu trong `web/visual/` là dữ liệu mẫu. Không import vào `src/`.

## Cố ý khác design

| Design | Hub | Vì sao |
|---|---|---|
| Mobile ẩn chân thanh bên | Chuông, Bảo mật, Đăng xuất lên hàng logo | Không thì trên điện thoại không đăng xuất được |
| Chân thanh chỉ có Đăng xuất | Thêm chuông và Bảo mật | Hai chức năng đang có, design chưa vẽ |
| Tab chỉ ở Learning | Cả Trading cũng có | Trading có ba trang |
| Có mục Studio | Chưa có | Chưa có trong registry |

## Khác plan

- `tile` và `Today` của `HubModule` để sang Bước 2, lúc có chỗ dùng. Bước này chỉ thêm `tone`.
- Nhánh tách từ `p6-age-recipient` (đầu PR #20), không phải `main`, vì PR đó còn chờ đo RAM. Nội dung như nhau sau khi merge.
- Vitest chạy tối đa 6 worker (`web/vite.config.ts`). Mặc định nó mở khoảng 21 worker trên máy 22 nhân, RAM 7,6 GB không đủ nên test đỏ ngẫu nhiên; code cũ cũng bị.

## Đã làm gì, từng bước

1. Viết test cho menu, tab, chân thanh; chạy thấy 8 test đỏ vì chưa có tính năng.
2. Tách `styles.css` thành `styles/` và một file CSS cạnh mỗi module, đổi màu cũ sang token.
3. Viết `Logo`, `HexIcon`, `Button`, `PageHeader`, `StateMessage`, rồi dựng lại thanh bên.
4. Chuyển menu con thành tab, bọc các trang bằng `LearningPage` và `TradingPage`.
5. Chụp ảnh, sửa ba chỗ lệch: logo xuống dòng ở 390px, "Bảo mật" chưa thẳng hàng, bảng việc tràn ngang.
6. Chạy e2e trên stack thật. Phải bật cả Temporal, không thì hai test duyệt đỏ.
