# Dựng lại giao diện Hub và landing theo design

> **Cho người thực hiện:** dùng `superpowers:executing-plans`, làm từng bước ở phiên chính, không giao code cho subagent. Đọc trước `CLAUDE.md`, skill `code-conventions`, `HANDOFF.md`.

**Đích:** các màn hình giống design, chạy bằng dữ liệu thật, không mất chức năng nào đang có.
**Cách làm:** sửa trên app `web/` và `landing/` hiện có, không dựng app mới. Giữ router, phiên đăng nhập, các hook gọi API và menu động theo registry; thay phần hiển thị.
**Nguồn design:** `docs/design/personal-hub-design/` (gọi tắt là `design/`). Số đo và màu lấy từ `style` trong `.dc.html`.

**Trạng thái:** Khánh cho bắt đầu 26/12/2026, theo mọi khuyến nghị bên dưới. Nhánh `ui-redesign`.

- [x] Bước 1 (26/12/2026)
- [x] Bước 2 (26/12/2026)
- [x] Bước 3 (27/12/2026)
- [x] Bước 4 (27/12/2026)
- [x] Bước 5 (27/12/2026)
- [x] Bước 6 (27/12/2026)

## Đã chốt (theo khuyến nghị)

1. **Phần design có mà backend chưa có thì sao?** Khuyến nghị: **không hiện, không giả số liệu**; đợt này không thêm endpoint. Danh sách ở mục "Chưa làm được".
2. **Landing: giữ Astro hay chuyển hẳn sang Vite SPA?** Khuyến nghị: **giữ Astro** (chạy trên Vite, component vẫn là React + TypeScript), vì spec §12.4 bắt chữ phải nằm trong HTML.
3. **Sửa spec §6 và §12.4?** Khuyến nghị: **có**. Design dùng `three` trực tiếp và nhân vật dựng bằng code; spec ghi React Three Fiber + drei, model glTF, camera bay khi cuộn.
4. **Nội dung landing.** Design ghi "Bảy năm" Java, nhưng cũng ghi tốt nghiệp 2021, còn trang hiện tại ghi năm năm. Khuyến nghị: **"Năm năm"**, tên **"Khánh"** có dấu, chân trang dùng link GitHub thay email.
5. **Đổi tên menu** "Học tập" → "Learning", "Giao dịch" → "Trading", "Kanban" → "Bảng việc"? Khuyến nghị: **có**, theo design.
6. **Bỏ giao diện tối của Hub?** Khuyến nghị: **có**, vì design chỉ có bản sáng.
7. **Thứ tự.** Khuyến nghị: tách nhánh `ui-redesign` từ `main` **sau khi PR #20 merge**, làm **trước P7** để trang ops viết thẳng trên giao diện mới.

## Chưa làm được vì thiếu API

- **Tổng quan:** ô hỏi trợ lý, giờ và số phút của từng việc, "Xếp lại kế hoạch".
- **Learning:** lọc theo nhãn, tiến độ "3/8 bước", khung "Hỏi ghi chú".
- **Trading:** vùng thanh lý, OI, funding, bốn điều kiện dùng tiền thật, kết quả tính theo R.
- **Auto engine:** danh sách quy trình Temporal, thời gian từng bước, "Chạy quy trình".
- **Khác:** "Giữ đăng nhập"; nút "Hoàn tác" sau khi duyệt (quyết định đã gửi signal); mục Studio (chưa có trong registry).
- Đáng thêm trước nhất: endpoint điều kiện tiền thật, vì `trading/domain/backtest.py` đã có sẵn công thức.

## Quy tắc chung

- Màu chỉ khai báo ở `tokens.css`, tên và giá trị chép đúng bảng Token trong HANDOFF. Ngoại lệ là canvas biểu đồ và cảnh 3D, vì chúng không đọc biến CSS.
- Điểm gãy 760px. Nút cao tối thiểu 44px. Focus: viền 3px `#5A5FF0`, cách 2px.
- Hub: không viền dày, không bóng, bo góc 10–20px. Landing: viền ink 3–5px, góc vuông, bóng đặc.
- Phông tự phục vụ, không gọi Google Fonts: CSP chỉ cho `'self'`. Đặt `assetsInlineLimit: 0` để Vite không nhúng phông dạng `data:` (cũng bị chặn).
- Package mới: `@fontsource/be-vietnam-pro` và `@fontsource/jetbrains-mono` (^6.0.0, OFL-1.1). Ngoài ra không thêm gì.
- Mỗi màn hình có đủ ba trạng thái design chưa vẽ: đang tải, lỗi, rỗng. Giá và tiền vẫn là chuỗi, chỉ đổi sang số khi vẽ.

## Vòng làm của mỗi bước (một phiên, một commit)

- Viết test, chạy `npx vitest run <file>` trong `web/` (hoặc `landing/`), xem fail đúng lý do; viết code tới khi xanh.
- Sửa e2e bị ảnh hưởng. Chạy `make web-check`, rồi `make up profile="web learning engine trading"` (cần Temporal), `make e2e-up`, `make seed-dev-user`, `make e2e-seed-trading`, `make e2e`.
- Chạy `make web-shots`: chụp ở 1440px và 390px, lưu vào `docs/design/shots/step-N/`. Mở cạnh ảnh design, sửa chỗ lệch, ghi chỗ cố ý khác.
- Viết `docs/notes/ui/step-NN-<tên>.md`: thứ tự đọc file, 3–5 đoạn code chính kèm `file:dòng` và lý do, chỗ dễ sai, từng việc đã làm. React và performance giải thích kỹ. Trong code có `LEARN`, `WATCH`, `JAVA≈`.
- Cập nhật `docs/progress.md` kèm output và link ảnh, `docs/learn/ui.md`, tick plan, commit. Báo xong rồi dừng.

## Bước 1: Token, phông, layout thanh bên

- **Trước tiên:** chép plan này thành `docs/plan-ui.md`; commit `docs/design/` trừ file `.zip`; sửa spec nếu mục 3 được duyệt.
- **CSS:** tách `web/src/styles.css` thành `web/src/styles/{tokens,base,shell}.css`; CSS riêng của trang nằm cạnh module. Trang chưa tới lượt vẫn phải dùng được.
- **Component** ở `web/src/hub/ui/`: `Logo`, `HexIcon({ tone })`, `Button({ variant: "primary" | "outline" | "text" | "danger" })`, `PageHeader({ title, actions })`, `StateMessage({ kind: "loading" | "error" | "empty", children })`.
- **`HubModule`** (`hub/modules.ts`) thêm trường tuỳ chọn: `tone`, `tile: { image, Summary }`, `Today`. Nhờ vậy shell và Tổng quan không phải biết tên module nào (G1).
- **Thanh bên:** mục lấy từ registry; service không có `tone` dùng `#D9DBEC`. Menu con chuyển thành tab trong trang: `ServiceTabs({ service })`. Thêm "Auto engine" kèm "N chờ", tạm trỏ `/approvals`. Chân thanh: tên từ `/me`, chuông, Bảo mật, Đăng xuất.
- **Cố ý khác design:** ở mobile design ẩn chân thanh bên, tức mất nút Đăng xuất. Ta đưa các nút đó lên hàng logo.
- **Hạ tầng chụp:** `web/visual/` và `playwright.visual.config.ts`, chạy với Vite dev, API giả bằng `page.route`, đồng hồ cố định 26/12/2026 20:00. Số liệu mẫu của design chỉ nằm ở đây. Thêm target `make web-shots`.
- **File khác:** `registry.yaml`, `registry.e2e.yaml`, `manifest.py` của learning và test của nó, `menuItem` trong `web/e2e/support.ts`.
- **Test:** menu dựng theo registry; service lạ vẫn có icon; service chết có `aria-disabled` và nhãn; trang đang mở có `aria-current="page"`; tab theo manifest; "1 chờ" khớp số yêu cầu; Đăng xuất vẫn thấy ở 390px (Playwright); build không có phông `data:`.
- **So với:** `hub-1.png` (trái), `hub-4.png` (hàng menu mobile).

## Bước 2: Đăng nhập và Tổng quan

- **`LoginPage`:** hai cột, "Vào căn cứ", ảnh `hero.png` trên nền tia. Giữ nguyên logic phiên, 2FA, báo lỗi 429. Nhãn vẫn là "Tên đăng nhập" vì API nhận username, không nhận email. Link giới thiệu trỏ `/`.
- **`OverviewPage`:** tiêu đề là ngày theo giờ Việt Nam; "Việc hôm nay"; "Cần bạn quyết định"; "Dịch vụ" là lưới ô lấy từ registry và `tile` của module.
- **Việc hôm nay** (`Today` của learning): việc chưa xong có hạn từ hôm nay trở về trước, quá hạn lên đầu. Bấm vòng tròn thì `moveTask` sang `done`, bấm lại thì về cột cũ. Phải đọc hết các trang qua `next_cursor`, không chỉ trang đầu.
- **Quyết định:** yêu cầu gần hết hạn nhất, dùng lại logic `ApprovalCard`, kèm "Còn N yêu cầu khác".
- **Ô dịch vụ:** Learning hiện số việc đang làm, Trading hiện số vị thế giả lập đang mở.
- "Đăng xuất mọi thiết bị" chuyển sang trang Bảo mật.
- **Test:** 23:30 UTC ngày 25/12 hiện "Thứ Bảy, 26 tháng 12"; việc quá hạn ở trang 2 vẫn hiện; đánh dấu xong bị lỗi thì trả lại trạng thái và báo; learning chết thì phần duyệt vẫn dùng được; không có yêu cầu thì báo rỗng; test đăng nhập và 2FA cũ vẫn xanh.
- **So với:** `hub-1.png` (phải), `hub-2.png` (trái), `hub-4.png` (mobile).

## Bước 3: Learning

- **Bảng việc:** ba cột màu `#F4F5FB`, `#DDF2FC`, `#DFF4EE`, có số lượng; thẻ trắng có hạn và nút "Bắt đầu" hoặc "Xong". Giữ kéo thả bằng chuột và bàn phím. "Thêm việc" đưa con trỏ tới ô nhập.
- Cột còn trang chưa tải thì hiện "50+", không hiện số sai. Nút trên thẻ dùng chung đường cập nhật với `dropCard`, không viết logic thứ hai.
- **Ghi chú:** danh sách bên trái, bài đọc bên phải. `/learning/notes/$noteId` thành trang đọc (`NoteView`); trình soạn hiện có chuyển sang `/learning/notes/$noteId/edit`, giữ cảnh báo chưa lưu và xung đột phiên bản. Khối code dùng JetBrains Mono.
- Trang việc và Tài liệu: chỉ thay giao diện. Tab Tài liệu giữ lại dù design không vẽ.
- **Test:** nút chuyển cột gọi đúng `move`; bấm đúp chỉ gửi một lần; lỗi thì thẻ về chỗ cũ; tiêu đề 200 ký tự không tràn thẻ (Playwright, 390px); mở thẳng URL một ghi chú; ghi chú đã xoá báo không tìm thấy; HTML độc vẫn vô hại.
- **So với:** `hub-2.png` (phải), `hub-3.png` (trái).

## Bước 4: Trading

- Giữ `lightweight-charts`: kéo, thu phóng và cập nhật 5 giây đang chạy tốt; SVG trong design chỉ là hình tĩnh. Đổi màu nến `#0B8F87` rỗng, `#E8563F` đặc; bỏ bảng màu tối.
- **`ChartPage`:** giá lớn; dòng "Chọn một nến để xem giá" qua `onHover(candle | null)` mới của `CandleChart`; thẻ tín hiệu; năm lệnh gần nhất kèm link sang Nhật ký.
- **Thẻ tín hiệu:** yêu cầu `pending`, `kind === "trading.entry"`, đúng cặp đang xem; hiện `entry`, `stop_loss`, `take_profit`. "Vào lệnh giấy" là duyệt, "Bỏ qua" là từ chối.
- **Trạng thái bot:** chỉ là nhãn "Bot đang chạy" hoặc "Đang dừng giao dịch", bấm thì sang Tài khoản. Không làm công tắc như design, vì tắt ở đây là kill switch và sẽ **đóng mọi vị thế**; hộp xác nhận giữ nguyên.
- Nhật ký và Tài khoản: thay giao diện, giữ màu đỏ cho lệnh không rõ và vị thế thiếu stop-loss.
- **Test:** tín hiệu ETH không hiện ở BTC; tín hiệu hết hạn hoặc đã duyệt trên Telegram thì báo, không có nút; lỗi giá vẫn báo biểu đồ đã cũ; giá in ra đúng chuỗi API; di chuột không dựng lại biểu đồ; kill switch vẫn cần xác nhận.
- **So với:** `hub-3.png` (phải), `hub-4.png` và `hub-5.png` (mobile).

## Bước 5: Auto engine

- Trang `/engine` thay trang Duyệt; `/approvals` chuyển hướng sang đây để link cũ còn chạy. Chuông mở `/engine?approval=<id>`.
- **Trái:** danh sách yêu cầu, chờ duyệt lên đầu; trạng thái có cả icon và chữ. **Phải:** chi tiết và dòng thời gian gồm hai mốc có thật: tạo yêu cầu, rồi quyết định (đang chờ, duyệt qua Hub hay Telegram, từ chối, hết hạn).
- Tên trường trong `details` đổi sang tiếng Việt bằng bảng nhãn; trường lạ hiện nguyên tên. Giữ đếm ngược và xử lý 409.
- **Test:** chuyển hướng; mở đúng yêu cầu từ URL; id lạ thì chọn mục đầu và báo; Telegram duyệt trước thì hiện kết quả; hết giờ khi đang mở thì mất nút; `details` rỗng hoặc lồng nhau không vỡ trang.
- **So với:** `hub-4.png` (trái), chỉ phần khung, danh sách và thẻ duyệt.

## Bước 6: Landing và nhân vật 3D

- **Trang:** `landing/src/pages/index.astro` ghép `Cover`, `Origin`, `Powers`, `Profile`, `Footer` ở `landing/src/components/`; nội dung ở `content/profile.ts`. Tiêu đề dùng Dela Gothic One, giấy phép OFL chép kèm phông.
- **3D:** chuyển `hero-scene.js` thành TypeScript ở `landing/src/scene/{toon,hero,mount}.ts`, giữ nguyên số đo hình khối. `mount(canvas: HTMLCanvasElement): { stop(): void } | null`. Bỏ `still()`, `preserveDrawingBuffer`, `Scene3D.tsx` và `@react-three/fiber`. `stop()` giải phóng cả geometry.
- **Khi nào chạy 3D:** giữ `scene-gate.ts`. Ảnh `hero.png` luôn có sẵn trong HTML, chỉ ẩn sau khi `mount` thành công. `three` tải bằng dynamic import.
- **Bốn năng lực:** island React, chữ của cả bốn có sẵn trong HTML; tắt JavaScript thì hiện hết.
- Tạo lại `og.png`, cập nhật `CREDITS.md` và e2e landing. Link "Vào Hub" trỏ `/hub/`.
- **Test:** HTML có đủ chữ khi không có JavaScript; không còn `claude.ai` hay `[email của bạn]`; `mount` trả `null` thì ảnh vẫn hiện; giảm chuyển động thì không tải `three`; unmount gọi `stop()`; JavaScript dưới 5 MB; 390px không cuộn ngang.
- **Kiểm thêm:** Lighthouse mobile đạt Performance ≥ 80, Accessibility ≥ 90, SEO ≥ 90 (spec §12.4). Design dùng three 0.160, dự án dùng 0.187, nên so kỹ màu và ánh sáng.
- **So với:** `landing-1.png`, `landing-2.png`, `landing-3.png`.

## Kết thúc

- [x] Agent `reviewer` xem diff cả nhánh: 11 lỗi, đã sửa hết ([ghi chú](notes/ui/step-07-review.md)); `make e2e` xanh.
- [x] Mở một PR (#22), CI xanh (gồm toàn bộ `make check`) thì merge.
- Lưu ý: merge vào `main` thì staging tự cập nhật giao diện mới.
