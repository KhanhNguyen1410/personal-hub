# P4b: Trading giả lập trên giá công khai

## Task 0: vì sao thay được cả sàn mà không đụng workflow
- Port `Exchange` là chỗ cắt: workflow và use case chỉ biết Protocol, nên đổi "sàn thật" thành "tài khoản trong Postgres"
  là thêm một adapter. Đây là DIP dùng thật, không phải bài tập.
- Paper vẫn dùng **giá thật**: chỉ phần tiền và lệnh là giả. Backtest dùng giá cũ; paper dùng giá đang chạy.

## Task 1: đọc nến mà không tự lừa mình
- API nến trả cả nến **đang chạy** và không có cờ báo. Lấy nhầm nó thì `high`/`low` còn đổi: kết luận "chưa chạm SL" có
  thể sai chỉ vài giây sau.
- Hai đồng hồ (máy mình, sàn) không bao giờ khớp hẳn. Lấy giá trị thận trọng hơn thay vì tin một bên.
- Thiếu dữ liệu thì **báo lỗi**, không nội suy: "không biết" và "không chạm" là hai câu trả lời khác nhau.
- `contextmanager` (`_parsing`) gom việc đổi lỗi parse thành lỗi domain về một chỗ. JAVA≈: một lambda bọc try/catch.

## Task 2: một tài khoản trong Postgres
- `SELECT ... FOR UPDATE` trên **một dòng** (tài khoản) biến mọi lệnh thành xếp hàng. Rẻ vì mỗi phút chỉ có vài lệnh. JAVA≈:
  `@Lock(PESSIMISTIC_WRITE)`.
- **Không giữ khoá khi chờ mạng.** Một request giá treo 10 giây trong transaction là 10 giây kill switch không đóng được gì.
- "Đóng một lần" nằm ở `WHERE closed_at IS NULL` + đếm số dòng, không ở `if` trong Python.
- Contract test (LSP): cùng 13 bài cho `FakeExchange` và `PaperExchange`. Adapter mới qua được bộ này thì workflow dùng được.
- `async with` + `yield` giữa `try` là chỗ đặt ranh giới transaction. JAVA≈: `TransactionTemplate`.

## Task 3: quét SL/TP bằng nến
- **Thanh toán lười:** không có tiến trình riêng canh giá. Ai đọc tài khoản thì thanh toán trước, nên worker tắt 3 ngày rồi
  bật lại vẫn đóng đúng phút.
- Con trỏ `checked_until` là một offset (≈ consumer offset của Kafka): chỉ tăng sau khi xử lý xong, xử lý lại vô hại.
- **Property test** (hypothesis): phát biểu "quét từng đoạn = quét một lần" rồi để máy tìm phản ví dụ. JAVA≈: jqwik.
- Nến chỉ có open/high/low/close: chạm cả SL lẫn TP thì không biết cái nào trước, nên chọn kết quả xấu.
