# Runbook: Bybit testnet cho `trading-worker`

Chỉ testnet (tiền ảo). Mainnet bị `TradingSettings` từ chối cho đến P8.

## Tạo key (Khánh làm; Claude không đọc file key)

1. Đăng nhập **https://testnet.bybit.com** (tài khoản riêng với bybit.com). Key của "Demo Trading" (trên bybit.com) **không**
   dùng được ở testnet: `api-testnet` trả `10003 API key is invalid`.
2. API → Create New Key → *System-generated*. Quyền: **Contract – Orders & Positions** (Read-Write). **Không** bật
   Withdraw/Transfer. IP: để trống (IP nhà đổi liên tục).
3. Xin USDT test (Assets → Request Test Coins), tài khoản Unified, **Position Mode = One-Way**. Worker kiểm lúc khởi động và
   dừng nếu là Hedge; nó không tự đổi.
4. Lưu hai giá trị, không xuống dòng thừa (`read -rs` không để secret trong shell history):
   ```
   read -rs v && printf '%s' "$v" > var/secrets/bybit_api_key
   read -rs v && printf '%s' "$v" > var/secrets/bybit_api_secret
   chmod 600 var/secrets/bybit_api_*
   ```

## Chạy thử

```
make trading-record-fixtures     # đặt lệnh nhỏ nhất BTCUSDT có SL/TP, tra, huỷ, đóng; ghi fixtures/bybit/
git diff services/trading/tests/fixtures/bybit      # đọc diff trước khi commit
make up profile="web learning engine trading trading-worker"
make seed-service-clients
make trading-inspect             # số dư, vị thế
```
- `record-fixtures` **từ chối ghi** nếu thấy key, secret hoặc chuỗi giống chữ ký, và ghi tất cả hoặc không file nào
  (riêng phần public ghi trước, không cần key).
- `record-fixtures` cũng **từ chối chạy** (`AccountNotFlat`) khi tài khoản đang có vị thế hoặc lệnh mở, vì nó đóng vị thế ở
  bước dọn dẹp. Đóng hết trước đã.
- `permission denied` khi đọc `/run/secrets/bybit_api_key`: đặt `HUB_TRADING_WORKER_UID`/`_GID` trong `.env` (`id -u`, `id -g`).
- `docker inspect <container> --format '{{json .Config.Env}}'` thấy các `HUB_TRADING_*` không bí mật, không có key.

## Nghiệm thu P4

```
make up profile="web learning engine trading trading-worker"
make seed-dev-user seed-service-clients
make trading-smoke                  # via=telegram: thêm profile telegram, bấm nút trong 5 phút
```
Đặt lệnh thật trên testnet, bật rồi nhả kill switch. Test dừng giữa chừng thì xem `make trading-inspect` và trang
Tài khoản trước khi chạy lại. Chi tiết: `docs/notes/p4/task-10-acceptance.md`.

- Smoke **không** tự nhả một kill switch đang bật: thấy halted là dừng ngay. Xem sàn, đợi snapshot sạch, rồi "Bật lại giao
  dịch" trên Hub trước khi chạy lại.
- Một lượt đủ (3 smoke Hub + 1 Telegram + seed e2e) dùng đúng 5 lệnh = `HUB_TRADING_MAX_TRADES_PER_DAY`; chạy lại cùng ngày
  (giờ VN) sẽ bị `daily_trade_limit`. Đợi qua 0 giờ VN hoặc tăng tạm giới hạn trong `.env` rồi chạy lại `make up`.

## Gỡ một lệnh `unknown`

Sync tự gỡ khi sàn có bằng chứng: lệnh vào của bot đã khớp, và còn vị thế có SL → `open`, hoặc hết vị thế và đủ closed-pnl →
`closed`. Còn lại nó nhắc mỗi giờ; giao dịch tay trên cùng cặp không được tính là bằng chứng.
Kill switch không nhả được khi còn lệnh `unknown`.

1. Xem sàn: `make trading-inspect` và trang Orders trên testnet.bybit.com.
2. Còn vị thế: đặt SL cho nó trên sàn (là lệnh của bot thì sync chuyển sang `open` trong 1 phút), hoặc đóng nó trên sàn.
3. Không còn vị thế, không còn lệnh vào đang chờ mà vẫn `unknown` (ví dụ lệnh chưa từng khớp):
   ```
   make trading-resolve id=<trade id> reason="không có lệnh trên sàn"
   ```
   `id` là mã 32 ký tự trong thông báo (`client_order_id` của lệnh vào). Lệnh bị từ chối nếu sàn còn vị thế hoặc lệnh vào
   chưa xong. PnL chỉ được ghi khi sàn có đủ closed-pnl; `pnl unknown` nghĩa là để trống.

`reason` là bắt buộc, không được để trống.

Lệnh này cũng dùng cho lệnh `open` bị nhắc "sàn chưa đủ closed-pnl". Lệnh đã khớp mà sàn chưa đăng đủ closed-pnl thì bị từ
chối ("try again later"): đợi vài phút, sync thường tự ghi. Chỉ khi chắc sàn sẽ không bao giờ đăng đủ thì thêm `without_pnl=1`:
lệnh đóng với PnL trống vĩnh viễn, và event trong nhật ký ghi lại lựa chọn đó.

## Xoay key, hoặc nghi lộ key

1. Xoá key trên testnet.bybit.com (API Management → Delete), tạo key mới, ghi đè hai file, `chmod 600`.
2. `make up profile="web learning engine trading trading-worker"` (hoặc `docker compose ... up -d --force-recreate trading-worker`).
3. Nghi lộ: kiểm `docs/`, fixture, log; `test_fixtures_contain_no_secrets` chạy trong `make check`.

## Lỗi thường gặp

| Triệu chứng | Nguyên nhân |
|---|---|
| `10003` | Key không thuộc testnet (key mainnet/Demo Trading), đã xoá, hoặc file chứa nhầm secret |
| `10004` | Secret sai (chữ ký không khớp) |
| `10002` | Đồng hồ lệch quá `recv_window` (WSL ngủ rồi dậy): `sudo hwclock -s` hoặc khởi động lại WSL |
| `10005` / `10010` | Key thiếu quyền / bị giới hạn IP |
| `110007` | Không đủ margin |
| `PositionModeUnsupported` | Đang Hedge Mode; đổi sang One-Way |
