# Bước 4: Trading

Ảnh: `docs/design/shots/step-4/`, đặt cạnh `hub-3.png` (phải), `hub-4.png`, `hub-5.png` trong `docs/design/personal-hub-design/screenshots/`.

## Đọc theo thứ tự này

1. `web/src/modules/trading/ChartPage.tsx`: trang chính, ghép các phần.
2. `web/src/modules/trading/CandleChart.tsx`: nơi duy nhất chạm thư viện biểu đồ.
3. `web/src/modules/trading/signal.ts`, `SignalPanel.tsx`: từ yêu cầu duyệt thành thẻ tín hiệu.
4. `web/src/hub/approvals/useNextPending.ts`: chọn yêu cầu để hiện, dùng chung với Tổng quan.
5. `web/src/modules/trading/BotStatus.tsx`, `PositionPanel.tsx`, `RecentTrades.tsx`.

## Đoạn code chính

### 1. Di chuột không vẽ lại biểu đồ
`ChartPage.tsx:88` và `ChartPage.tsx:131`

Di chuột đổi state `hovered`, nên `ChartPanel` render lại. Biểu đồ không vẽ lại nhờ hai thứ đi cùng nhau:

- `useMemo` trả về **cùng một object** khi dữ liệu nến không đổi.
- `memo` ở `CandleChart` so từng prop bằng `===`, thấy y như cũ thì bỏ qua.

Truyền thẳng `setHovered` vì React bảo đảm hàm này không đổi. Viết `onHover={(t) => setHovered(t)}` là tạo hàm mới mỗi lần render, `memo` mất tác dụng. Test "reads the candle under the pointer…" đỏ ngay khi viết như vậy.

### 2. Hàm đăng ký một lần vẫn gọi được prop mới
`CandleChart.tsx:158`

Biểu đồ là object ngoài React, tạo một lần lúc mount. Hàm đăng ký lúc đó giữ mãi props của lần render đầu (stale closure). Đọc qua `latest.current` thì luôn lấy bản mới nhất. JAVA≈: lambda giữ tham chiếu tới một holder thay vì giữ giá trị.

### 3. Chỉ nhớ giờ của nến
`chartData.ts:43`

State là **giờ** của nến, không phải cả nến. Nến cuối còn chạy, mỗi 5 giây có giá mới; nếu nhớ cả nến thì dòng chữ đứng im trong khi biểu đồ đi tiếp. Tra lại từ dữ liệu API cũng giữ được chuỗi giá gốc, vì điểm trên canvas đã đổi sang `number`.

### 4. Kiểm kiểu ở biên
`signal.ts:23`

`details` là JSON tự do. `signalOf` kiểm một lần rồi trả ra object có kiểu. Thiếu một con số thì trả `null`: không cho bấm "Vào lệnh giấy" khi chưa thấy đủ số. Yêu cầu đó vẫn nằm trong Auto engine.

### 5. Thẻ không tự đổi dưới con trỏ
`useNextPending.ts:19`

Tách từ `NextDecision` để hai nơi dùng chung. Duyệt xong, thẻ cũ ở lại và báo kết quả; muốn xem tín hiệu kế thì bấm. Nếu tự nhảy sang thẻ mới, cú bấm thừa sẽ duyệt nhầm. `key={symbol}` ở `SignalPanel` xoá state này khi đổi cặp.

## Dễ sai

- `halted = false` **không** có nghĩa là bot đang chạy. Worker chết thì cờ vẫn tắt. `BotStatus.tsx:15` xem thêm giờ đối soát: im quá 5 phút là "Bot không phản hồi", cùng ngưỡng với cảnh báo `SyncStale`.
- Chạm trên điện thoại không di chuyển crosshair, nên phải đăng ký cả `subscribeClick`.
- Nến tăng có màu nền `transparent`; thư viện lấy luôn màu đó cho nhãn giá mới nhất và vẽ ra đen. Đặt `priceLineColor` để tránh.
- Màu lãi/lỗ chỉ nhắc lại dấu `+` và `-` (`format.ts:30`), không đứng một mình.
- Tên các trường trong `signal.ts` phải khớp `_approval_spec` ở `services/trading/src/trading/adapters/temporal/workflows.py`.

## Cố ý khác design

| Design | Hub | Vì sao |
|---|---|---|
| Vùng thanh lý, OI, funding, bốn điều kiện tiền thật | Không có | Chưa có API |
| Công tắc "Bot đang chạy" | Nhãn, bấm thì sang Tài khoản | Tắt ở đây là kill switch, sẽ đóng mọi vị thế |
| Nút "Hoàn tác" sau khi quyết định | Không có | Quyết định đã gửi cho workflow |
| Kết quả theo R, có giá ra | Lãi/lỗ USDT và trạng thái | API không có hai số đó |
| `96.480` | `96480` | Giữ đúng chuỗi của API |
| Lệnh của mọi cặp | Lệnh của cặp đang xem | Dùng lại dữ liệu đã tải để đánh dấu trên biểu đồ |
| Biểu đồ SVG tĩnh | `lightweight-charts` | Kéo, thu phóng, cập nhật 5 giây |
| Thẻ có ba mức giá | Thêm khối lượng và rủi ro | Cần biết mất tối đa bao nhiêu trước khi bấm |

## Đã làm gì, từng bước

1. Viết test cho tín hiệu, trạng thái bot, giá dưới con trỏ, lệnh gần đây; chạy thấy 28 test đỏ.
2. Tách `useNextPending` và cho `ApprovalCard` nhận tiêu đề, nhãn nút, nội dung riêng. Phần xử lý hết hạn và 409 không phải viết lại.
3. Dựng lại trang Biểu đồ; thay giao diện Nhật ký và Tài khoản.
4. Chụp ảnh, sửa nút xuống dòng, viền trục quá đậm, bảng bị bóp trên điện thoại.
5. Chạy e2e. Một test đăng nhập hai lớp đỏ: trang đăng nhập xoá ô mã sau mỗi lần lỗi, còn helper bấm lại mà không điền lại mã. Sửa `web/e2e/support.ts`.
