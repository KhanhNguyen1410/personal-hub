# P4b: Trading giả lập trên giá công khai

## Task 0: vì sao thay được cả sàn mà không đụng workflow
- Port `Exchange` là chỗ cắt: workflow và use case chỉ biết Protocol, nên đổi "sàn thật" thành "tài khoản trong Postgres"
  là thêm một adapter. Đây là DIP dùng thật, không phải bài tập.
- Paper vẫn dùng **giá thật**: chỉ phần tiền và lệnh là giả. Backtest dùng giá cũ; paper dùng giá đang chạy.
