# Personal Hub: bàn giao design cho Claude Code

Mục tiêu: dựng lại các màn hình này bằng React + TypeScript + Vite, giống design, giao diện tiếng Việt.

## Đọc file thế nào

- `screenshots/`: ảnh chụp, xem trước để biết đích đến. Một ảnh có thể chứa nhiều màn hình.
- `landing/`, `hub/`: nguồn design. File `.dc.html` là **bản tham chiếu, không phải code để chép vào dự án**, và không mở trực tiếp bằng trình duyệt được vì thiếu `support.js`.
- Cú pháp trong `.dc.html`: `{{ x }}` là giá trị trả về từ `renderVals()` ở cuối file; `<sc-for>` là lặp; `<sc-if>` là điều kiện; `<dc-import name="ThanhBen">` là component con. `style="..."` chứa số đo và màu chính xác.
- `assets/`: ảnh, phông tiêu đề và mã cảnh 3D.

## Màn hình

| File | Route gợi ý | Nội dung |
|---|---|---|
| `landing/Main.dc.html` | `/` | Trang giới thiệu, công khai |
| `hub/DangNhap.dc.html` | `/login` | Đăng nhập |
| `hub/Main.dc.html` | `/hub` | Tổng quan |
| `hub/Learning.dc.html` | `/hub/learning` | Bảng việc |
| `hub/GhiChu.dc.html` | `/hub/learning/notes` | Ghi chú và hỏi ghi chú |
| `hub/Trading.dc.html` | `/hub/trading` | Biểu đồ, tín hiệu, điều kiện dùng tiền thật |
| `hub/Engine.dc.html` | `/hub/engine` | Quy trình và duyệt |
| `hub/ThanhBen.dc.html` | layout chung của `/hub` | Thanh bên |

Các file `DiDong*.dc.html` chỉ hiển thị lại màn hình gốc ở bề ngang 390px. Điểm gãy là 760px.

## Token

| Tên | Giá trị | Dùng cho |
|---|---|---|
| ink | `#1B1F4B` | Chữ, nút chính, viền truyện tranh |
| muted | `#53577F` | Chữ phụ |
| line | `#E3E5F1` | Đường kẻ |
| surface | `#F4F5FB` | Thanh bên, ô nhập |
| link | `#3F44CF` | Liên kết, nút chữ |
| focus | `#5A5FF0` | Viền focus, đường OI và cột funding |
| saffron | `#FFC02A` | Trading, logo, vùng thanh lý. Nền nhạt `#FFF3CF` cho việc chờ quyết định |
| sky | `#8FD3F2` | Learning. Nền nhạt `#DDF2FC` |
| coral | `#F2503B` | Auto engine, nền landing |
| teal | `#14B3A0` | Studio, áo nhân vật |
| success | `#0B7F7A` | Trạng thái xong |
| danger | `#B93220` | Trạng thái hỏng |
| nến tăng / giảm | `#0B8F87` / `#E8563F` | Tăng rỗng ruột, giảm đặc ruột, để không chỉ dựa vào màu |

- Phông: Be Vietnam Pro cho toàn bộ chữ, Dela Gothic One chỉ cho tiêu đề ở landing, JetBrains Mono cho code.
- Landing: viền ink 3 đến 5px, góc vuông, bóng đặc không mờ. Hub: không viền dày, không bóng, bo góc 10 đến 20px.

## Nhân vật 3D

`assets/3d/hero-scene.js` là mã nguồn, cần gói `three` (design dùng bản 0.160).
`mount(canvas)` vẽ nhân vật và trả về `{ stop() }`; gọi `stop()` khi component unmount. Trả về `null` nếu máy không có WebGL, khi đó hiện `assets/img/hero.png`.
Mã đã tôn trọng cài đặt giảm chuyển động. Nên tải trễ (dynamic import) để `/hub` không phải tải three. Hàm `still()` chỉ dùng để xuất ảnh tĩnh, có thể bỏ khỏi bản chạy thật.

## Lưu ý

- Mọi số liệu, công việc, ghi chú trong Hub là **dữ liệu mẫu**. Thay bằng API, đừng đưa vào code như hằng số.
- Chưa có hành vi trong design: gửi câu hỏi, Viết ghi chú, Chạy quy trình, Xếp lại kế hoạch, đăng nhập thật.
- Chưa thiết kế: trạng thái đang tải, lỗi, rỗng, và màn hình Studio.
- `[email của bạn]` ở chân landing cần thay. Các link `claude.ai` trong design cần đổi thành route nội bộ.
- Giữ: nút cao tối thiểu 44px, `aria-*`, nhãn cho ô nhập, viền focus.
