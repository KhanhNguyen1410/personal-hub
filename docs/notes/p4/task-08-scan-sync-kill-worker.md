# Task 8: scan, sync, `KillSwitchWorkflow`, worker, CLI

## Cách dùng
- Worker: `make up profile="web learning engine trading trading-worker"` (cần 3 file `var/secrets/okx_api_*`; thiếu file thì `up` lỗi, worker không khởi động được vì `OkxCredentials()` không đọc được key). Worker làm theo thứ tự: nối Temporal → `ensure_net_mode` → tạo Schedule `trading.scan` (15 phút, offset 10 s, catch-up 5 phút) và `trading.sync` (60 s, catch-up 1 phút), cả hai `SKIP` khi chồng.
- `make trading-signal symbol=BTC-USDT-SWAP side=buy` (tín hiệu tay, vẫn qua risk gate + duyệt), `make trading-scan`, `make trading-inspect`. `make seed-service-clients` tạo `trading-worker` (secret `HUB_SERVICE_SECRET_TRADING_WORKER`, `make setup` sinh) và thêm `trading:kill` cho `telegram-bot`.
- API `trading` nối Temporal lười (lần gọi kill đầu tiên): Temporal chết thì API vẫn lên, vẫn ghi `halted` rồi trả 503.

## Quy tắc tiền (mỗi dòng có test)
- Kill switch: `cancel_all` → tối đa 3 vòng [quét → đóng từng symbol (NO_RETRY) → settle → chờ 5 s] → quét lần cuối → `cancel_all` lần cuối (dọn SL/TP của lệnh vào muộn). `clean` = không vị thế và không lệnh `placing`.
- `clOrdId` đóng của kill switch = `k` + 12 hex halt + 8 hex **run** + symbol bỏ `-`/`SWAP` + số vòng (vd. `k0123456789abdeadbeefBTCUSDT1`, 29 ký tự, chỉ chữ+số, hợp cả `orderLinkId` ≤ 36 của Bybit). Run id nằm trong id vì `halt()` giữ `halt_id` khi đang halted: gọi lại API sau một lần "chưa sạch" là run mới cùng halt id.
- Đóng lại ở vòng sau với id mới là an toàn (chỉ đóng vị thế HIỆN CÓ, không có size, không đảo chiều); đó không phải gửi lại lệnh vào. Không activity nào của kill switch đặt lệnh vào.
- Lệnh `placing` còn trẻ (< `PLACING_ORPHAN_AFTER` = 15 phút) là của TradeWorkflow; kill switch và sync chỉ ĐỌC nó. Chỉ lệnh cũ hơn mới bị ghi, bằng `transition` (bị chặn nếu hàng đã đổi, rồi bỏ qua).
- Sync mỗi phút: lưu snapshot (dấu giờ lấy TRƯỚC khi đọc sàn); `open` mà sàn hết vị thế → `closed` với pnl = tổng `closed_pnl(symbol, since=opened_at)` (positions-history không có order id); `unknown` chỉ nhắc lại mỗi giờ; `placing` mồ côi → `open` (đúng SL kế hoạch, hoặc chưa thấy vị thế) / `failed` / `unknown`+critical; vị thế thiếu SL đúng → ghi `unknown` TRƯỚC, tra id `x...`, rồi đóng một lần.
- Halted mà snapshot còn vị thế (Khánh chốt 22/12): sync khởi động vòng kill MỚI nếu không có workflow kill nào đang chạy (`is_running`), và báo critical mỗi phút.

## Vòng sửa 1 (review)
- Kill switch chạy chồng với TradeWorkflow đang `_verify`: vị thế biến mất (kill đóng) hoặc mất SL (kill `cancel_all`). Nếu DB báo halted (activity `is_halted`) thì trade ghi `open` + notify info, KHÔNG `unknown`/critical và KHÔNG đóng lần hai; sync ghi `closed` theo closed_pnl. Không halted: như cũ (`unknown` + critical / đóng khẩn cấp). Không đọc được halt → đường thận trọng.
- `KillSwitchWorkflow`: quét lỗi (sàn không trả lời sau HTTP_CALL) = chưa sạch, giữ symbol đã biết, quét lại sau 5 s; quét lỗi không tính vào 3 vòng nhưng có trần `KILL_MAX_SCAN_FAILURES`=3. Luôn có một thông báo tổng kết; critical nếu chưa sạch HOẶC có lần quét lỗi.

- Vòng sửa 2: vị thế thiếu SL khi halted VẪN bị đóng khẩn cấp (reduce-only, vô hại nếu kill đã đóng; kill có thể đã chết), rồi ghi `open` + info; critical chỉ khi không rõ lệnh đóng có tới sàn. Vị thế biến mất khi halted: giữ nguyên (`open` + info). Trần quét lỗi đúng 3 lần.
- Ruling: activity `is_halted` mới KHÔNG dùng `workflow.patched`: chưa deploy lần nào nên chưa có history thật; phải thêm `patched` từ lần deploy đầu tiên trở đi.

## Bẫy
- `RECONCILE` có `non_retryable_error_types` theo TÊN lớp (`ExchangeAuthFailed`, `ExchangeRejected`); đổi tên lớp là đổi hành vi.
- Test scan: workflow id theo `(symbol, strategy, nến)` và server test dùng chung, nên mỗi test cần nến riêng. `env.sleep()` của time-skipping timeout khi có worker; đừng đợi `result()` của child đang chờ duyệt.
- `FakeExchange(clock=...)`: `closed_at` của pnl giả theo đồng hồ của test.

## Giới hạn còn lại
- Chưa chạy thật trên sàn (chờ key). `fees` của lệnh đóng để trống (pnl của sàn đã trừ phí). Lệnh `open` mà sàn không bao giờ có bản ghi pnl sẽ ở `open` mãi (sync không đoán); `unknown` do người xử lý.
- Adapter OKX sẽ được thay ở Task 8b; code Task 8 chỉ dùng port.
