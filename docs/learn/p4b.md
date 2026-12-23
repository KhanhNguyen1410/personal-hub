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
