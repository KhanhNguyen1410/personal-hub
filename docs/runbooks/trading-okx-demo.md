# Runbook: OKX Demo Trading cho `trading-worker`

Chỉ Demo (tiền ảo). Live bị `TradingSettings` từ chối cho đến P8.

## Tạo key (Khánh làm; Claude không đọc file key)

1. OKX → Trade → **Demo Trading** → Personal Center → **Demo Trading API** → Create API key.
2. Quyền: **Read** và **Trade**. **Không** bật Withdraw (key demo không rút được, nhưng giữ thói quen).
3. IP: để trống (IP nhà đổi liên tục). Đổi lại, key này chỉ có tác dụng trên Demo.
4. Trong Demo Trading → Settings: đặt **Position mode = One-way (net)**. Adapter kiểm `posMode == net_mode` lúc khởi động
   và dừng với lỗi rõ ràng nếu khác; nó không tự đổi.
5. Lưu ba giá trị vào ba file, **không** có xuống dòng thừa:
   ```
   var/secrets/okx_api_key        var/secrets/okx_api_secret        var/secrets/okx_api_passphrase
   chmod 600 var/secrets/okx_api_*
   ```
6. Dán giá trị bằng `read -rs v && printf '%s' "$v" > var/secrets/okx_api_key` (không dùng `echo`, vì thêm `\n`; `read -rs` không để secret trong shell history).

## Chạy thử và ghi fixture

```
docker compose --env-file .env -f deploy/compose/compose.yaml --profile trading-worker run --rm \
  -v "$PWD/services/trading/tests/fixtures/okx:/fixtures" trading-worker \
  python -m trading.adapters.temporal.cli record-fixtures --out /fixtures
docker compose --env-file .env -f deploy/compose/compose.yaml --profile trading-worker run --rm trading-worker \
  python -m trading.adapters.temporal.cli inspect
git diff services/trading/tests/fixtures/okx   # đọc diff trước khi commit: file `docs` thành `recorded`
```
- `record-fixtures` đặt một lệnh nhỏ nhất (minSz) có SL/TP trên BTC-USDT-SWAP, tra, huỷ, đóng. Nó **từ chối ghi** nếu thấy key,
  secret, passphrase hoặc chuỗi giống chữ ký trong phản hồi, và ghi tất cả hoặc không file nào.
- Lỗi `permission denied` khi đọc `/run/secrets/okx_api_key`: container phải chạy bằng uid sở hữu file. Đặt
  `HUB_TRADING_WORKER_UID`/`HUB_TRADING_WORKER_GID` trong `.env` (`id -u`, `id -g`).
- Kiểm không có key trong môi trường container: `docker inspect <container> --format '{{json .Config.Env}}'` chỉ thấy
  `HUB_TRADING_OKX_ENVIRONMENT`, không thấy `OKX_API_*`.

## Xoay key

1. Tạo key mới trên OKX (bước trên), ghi đè ba file, `chmod 600`.
2. `docker compose ... up -d --force-recreate trading-worker`.
3. Xoá key cũ trên OKX.

## Khi nghi lộ key

1. Xoá key trên OKX ngay (Demo Trading API → Delete). Key demo không rút tiền được, nên rủi ro là lệnh ảo.
2. `git log -p -S'<vài ký tự đầu của key>'` và kiểm `docs/`, fixture, log; test `test_fixtures_contain_no_secrets` chạy trong `make check`.
3. Tạo key mới (mục trên).

## Lỗi thường gặp

| Triệu chứng | Nguyên nhân |
|---|---|
| `50102` | Đồng hồ lệch quá 30 giây (WSL ngủ rồi dậy): `sudo hwclock -s` hoặc khởi động lại WSL |
| `50111`-`50114` | Key, secret hoặc passphrase sai, hoặc dùng key live với header demo |
| `50101` | Key demo gọi vào môi trường live (thiếu `x-simulated-trading: 1`) |
| `51008` | Không đủ margin trên tài khoản demo |
| `PositionModeUnsupported` | Tài khoản đang ở long/short mode; đổi sang One-way (net) |
