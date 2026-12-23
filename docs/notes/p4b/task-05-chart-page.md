# P4b Task 5: trang biểu đồ

- `CandleChart.tsx` là file **duy nhất** import `lightweight-charts`. jsdom không có canvas nên test giả đúng file này; phần
  tính toán (`chartData.ts`) test thật.
- Thư viện không biết múi giờ, in mọi mốc theo UTC. Dữ liệu được cộng 7 giờ ở `chartData.ts`, **không** cộng ở chỗ khác.
- `chartData.ts` là chỗ duy nhất đổi giá từ chuỗi sang `number`, chỉ để vẽ. Chữ số hiện ra luôn lấy từ chuỗi của API.
- Dữ liệu mới của cùng cặp và khung đi qua `series.update`, không `setData`: `setData` làm biểu đồ nhảy khi đang kéo xem lại.
- Đường SL/TP có thể còn hiện vài chục giây sau khi giá đã vượt qua: vị thế chỉ đóng khi nến 1 phút đã đóng và sync chạy tới.
  Vì vậy lãi/lỗ tạm tính luôn kèm giờ chụp.
- Nến tăng rỗng, nến giảm đặc; long/short luôn có chữ. Không cần phân biệt được xanh với đỏ.
- Logo TradingView trong biểu đồ là yêu cầu ghi nguồn của thư viện, đừng tắt `attributionLogo`.
- Route `/trading/chart` tải lười: thư viện nằm ở chunk riêng, không vào gói chính.
- Ảnh chụp với giá thật cho ra hai lỗi mà test không thấy: nhãn "Mở long" bị cắt ở mép phải (thêm `rightOffset`), và "Khả dụng"
  có 24 chữ số lẻ (`amount()` cắt ở chữ số thứ 8).
- Gọi `npx` phải kèm `--no-install`: ở thư mục không có `node_modules/.bin/biome`, `npx biome` tải về một gói **khác** cùng tên trên
  npm. `make web-check` không dính vì chạy qua npm script.
