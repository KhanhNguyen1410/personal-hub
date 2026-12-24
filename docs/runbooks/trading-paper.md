# Runbook: trading giả lập (`trading-worker`)

Không có key sàn. Giá lấy từ `https://api.bybit.com/v5/market/*` (công khai); vị thế và số dư nằm trong Postgres của `trading`.
Luật mô phỏng: `docs/adr/019-paper-trading.md`.

## Chạy

```
make up profile="web learning engine trading trading-worker"      # thêm telegram để duyệt trên điện thoại
make seed-dev-user seed-service-clients
make trading-inspect                               # số dư, vị thế (JSON)
make trading-signal symbol=BTCUSDT side=buy        # tín hiệu tay; vẫn qua risk gate và phải duyệt
```
- Vốn ảo ghi một lần lúc tạo tài khoản, từ `HUB_TRADING_STARTING_EQUITY` (10 000). Đổi biến sau đó không đổi số dư.
- SL/TP xét mỗi phút bằng nến 1 phút đã đóng. Từ lúc giá chạm tới lúc nhật ký ghi `closed` mất tối đa khoảng 2 phút.
- Worker tắt bao lâu cũng được: bật lại thì nó xét bù từng phút và đóng đúng giờ của cây nến đã chạm.

## Worker không lên

| Triệu chứng | Nguyên nhân |
|---|---|
| `process_crashed`, `ExchangeUnavailable: GET /v5/market/tickers ...` | Không tới được `api.bybit.com`. Thử `curl -s "https://api.bybit.com/v5/market/time"`; mạng công ty hoặc quốc gia có thể bị chặn (HTTP 403) |
| Worker lên nhưng `SyncStale` | Giá mất giữa chừng: không vị thế nào bị đóng bừa, có giá lại thì tự bắt kịp |
| Trang biểu đồ báo không có giá (503) | Cùng nguyên nhân, ở process `trading` |

## Gỡ một lệnh `unknown`

Sync tự gỡ khi tài khoản giả có bằng chứng: lệnh vào đã khớp, và còn vị thế có SL → `open`, hoặc vị thế đã đóng → `closed`.
Còn lại nó nhắc mỗi giờ. Kill switch không nhả được khi còn lệnh `unknown`.

1. `make trading-inspect`: còn vị thế thì để sync xử lý, hoặc bật kill switch để đóng nó.
2. Không còn vị thế mà vẫn `unknown` (ví dụ lệnh chưa từng khớp, hoặc lệnh testnet cũ từ trước P4b):
   ```
   make trading-resolve id=<trade id> reason="không có trong tài khoản giả"
   ```
   `id` là mã 32 ký tự trong thông báo. Lệnh bị từ chối nếu còn vị thế. `reason` bắt buộc.
3. Bị từ chối vì chưa có closed-pnl mà chắc sẽ không bao giờ có: thêm `without_pnl=1`; lệnh đóng với PnL trống vĩnh viễn và
   event ghi lại lựa chọn đó.

## Vị thế kẹt vì sàn thiếu một nến

Dấu hiệu: `SyncStale` không dứt và log lặp lại `<cặp>: the 1m candle of <giờ> is missing` với **cùng một giờ**, trong khi trang biểu đồ
vẫn có nến mới. Hệ thống không đoán nến, nên sync, lệnh mới và cả lệnh đóng của cặp đó đều dừng.

1. Chờ ít nhất 30 phút: sàn thường bổ sung nến sau bảo trì.
2. Vẫn thiếu: xem trên trang biểu đồ (khung 5m) quanh giờ đó giá có chạm SL/TP không, và ghi lại. Khoảng bị bỏ qua sẽ **không**
   được xét SL/TP.
3. Khánh tự chạy trong Postgres (schema `trading`), thay giờ bằng phút **kế sau** phút bị thiếu:
   ```sql
   UPDATE trading.paper_positions SET checked_until = '2026-12-23T12:04:00Z'
   WHERE symbol = 'BTCUSDT' AND closed_at IS NULL;
   ```
4. Lượt sync kế tiếp xét tiếp từ đó. Muốn đóng luôn thì bật kill switch.

## Dọn key testnet cũ (Khánh làm)

Code và Compose không còn đọc hai file key. Xoá key trên testnet.bybit.com (API Management → Delete), rồi xoá
`bybit_api_key` và `bybit_api_secret` trong `var/secrets/`.
