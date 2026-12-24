# P4b / Task 3: quét SL/TP

- `find_exit` thuần, trả lần chạm **đầu tiên**. Quét một lần và quét chia nhiều đoạn cho cùng kết quả (property test).
- `settle_due` chạy trước `positions`, `equity`, `place_entry`. `close_position` chỉ thanh toán **đúng cặp đó**: cặp khác mất
  nguồn giá không được chặn kill switch.
- Một cặp lỗi thì các cặp khác vẫn được thanh toán, rồi mới ném lỗi. Sync thấy lỗi, không lưu snapshot, và `SyncStale` kêu
  nếu kéo dài.
- `checked_until` chỉ tăng khi đã xét đủ nến. Thiếu nến thì không đổi gì.
- Lỗi lúc commit khi đang thanh toán là `ExchangeUnavailable`, không phải `OrderOutcomeUnknown`: không có lệnh nào để tra,
  lần quét sau tự ra cùng kết quả.
- SL chạm ngay lúc TradeWorkflow kiểm SL: `PositionNotVisible` → trade `unknown` → sync có đủ closed-pnl → `closed`. Có một
  cảnh báo critical trước đó; đúng thiết kế P4, không sửa workflow.
- Đối chiếu backtest: mọi lệnh của hai chiến lược trên file nến 11/2026 ra cùng giá thoát và PnL.
- WATCH khi test: ném lỗi trong hook `commit` của SQLAlchemy để lại connection hỏng trong pool; test phải `dispose()`.
