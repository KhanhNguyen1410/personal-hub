# Task 4c: size lệnh tính cả phí và trượt giá

- `per_unit_risk(entry, stop_loss, limits)` (`domain/sizing.py`) là nguồn duy nhất cho size và `OrderPlan.risk_amount`.
- `RiskLimits.taker_fee` / `slippage` lấy từ `TradingSettings.taker_fee` / `backtest_slippage`. Task 7/8 (bootstrap thật) phải truyền hai giá trị này
  khi dựng `RiskLimits`, nếu không sẽ lỗi thiếu tham số (cố ý: không có mặc định).
- Builder test `limits()` mặc định 0.0005 / 0.0002 (bằng settings), nên golden phản ánh cấu hình thật. Test cần số tròn dùng `limits(taker_fee="0", slippage="0")`.
- Giới hạn còn lại: phí/trượt giá của **take-profit** không vào ngân sách rủi ro (chỉ giảm lời). Phí tài trợ (funding) của perp chưa tính.
- Backtest tính PnL bằng `BacktestConfig.taker_fee/slippage` riêng; builder và settings phải giữ cùng giá trị thì mô phỏng khớp ngân sách size.
