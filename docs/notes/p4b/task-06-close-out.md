# P4b Task 6: paper-smoke, review và lỗi 10006

## make paper-smoke
- Chạy trên stack `personal-hub-obs` (`make obs-up` trước). Mất 8–13 phút vì nó chờ phút **thật** đóng: long chạm SL + short chạm TP,
  short chạm SL + long chạm TP, kill switch khi có vị thế, API vẫn trả lời khi worker và Temporal chết.
- PnL được tính lại trong test từ luật của ADR-019, không gọi code đang kiểm.
- Fixture `stack` tự từ chối approval còn treo và đóng vị thế sót của lần chạy hỏng trước.

## Lỗi 10006 (Too many visits)
- Gặp lúc 15:30 UTC ngày 23/12 khi kiểm giá thật. **Không phải do ta gọi nhiều:**

| Nguồn | Request mỗi phút |
|---|---|
| Worker, 2 vị thế mở: sync mỗi phút (2 nến + 4 giá, có test đếm) | 6 |
| Worker: scan mỗi 15 phút (2 cặp) | ~0,1 |
| Script kiểm tạm: đọc tài khoản mỗi 30 giây | ~14 |
| Trang biểu đồ đang mở (5 giây một lần, có cache 3 giây) | 12 |
| **Giới hạn trong tài liệu Bybit** | 600 mỗi **5 giây** mỗi IP (= 7 200 mỗi phút) |

- Đo lại ngày 24/12 với giá thật, worker và script nhẹ hơn: 8–10 request mỗi phút, không bị từ chối. Bybit không trả header `X-Bapi-Limit*`
  cho endpoint công khai nên không đọc được hạn mức còn lại.
- Tài liệu: https://bybit-exchange.github.io/docs/v5/rate-limit. Vượt giới hạn IP thì trả HTTP 403; `10006` là giới hạn theo giây của API.
  Tài liệu không ghi số riêng cho `/v5/market/*`.
- Nguyên nhân phía ngoài **chưa chứng minh được**: khả năng nhất là IP mạng nhà dùng chung với nhiều người (CGNAT, VPN) hoặc giới hạn tạm
  phía Bybit. Vì vậy code phải chịu được nó, thay vì giả định không gặp.
- Cách chịu: ruling 17. Quét SL/TP không mất nến vì `checked_until` chỉ tăng sau khi đọc đủ (`test_rate_limited_prices.py`).

## Sửa sau review (`reviewer` và `/code-review high`)
- Kill switch bị một cặp mất giá chặn; trade kẹt `unknown` khi mất giá trước lúc đặt; đồng hồ máy chậm; hỏi giá tuần tự làm hết 15 giây;
  biểu đồ sập khi sàn trả lượt nến cũ hơn; điểm đóng lệch một nến; trade của cặp khác đẩy điểm mở/đóng khỏi trang đầu.

## Phát hiện review KHÔNG sửa
| Phát hiện | Vì sao để lại |
|---|---|
| Sàn thiếu vĩnh viễn một nến thì vị thế kẹt, gỡ bằng SQL (runbook) | Lệnh bỏ qua nến, hoặc cho đóng tay khi chưa quét được, là đổi luật mô phỏng: chờ Khánh |
| Quét bù không lưu tiến độ từng trang | Chỉ đáng kể khi worker tắt nhiều tuần; 3 ngày là 5 request |
| `FakeExchange.candles_since` không báo thiếu nến ở hai đầu | Adapter thật có test riêng cho việc này |
| Danh sách cặp BTC/ETH ghi cứng ở FE | Cấu hình hiện chỉ có hai cặp đó |
| Khoá cache nến gồm `limit` | Cần token `trading:read`; Hub chỉ có một người dùng |
| `cli.py` tự lắp `PaperExchange` | CLI cũ đã làm vậy với `BybitExchange`; dọn riêng |
