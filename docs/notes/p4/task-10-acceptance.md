# Task 10: nghiệm thu P4 (Bybit testnet)

## Dùng

```
make up profile="web learning engine trading trading-worker"   # + telegram khi via=telegram
make seed-dev-user seed-service-clients
make trading-smoke                  # duyệt qua Hub API
make trading-smoke via=telegram     # bấm nút trên điện thoại trong 5 phút
```
E2E của trang Giao dịch (không cần sàn, **phải dừng `trading-worker`**):
```
make e2e-up && make seed-dev-user && make e2e-seed-trading && make e2e
```

## Trạng thái nghiệm thu: CHƯA ĐẠT

- Testnet từ chối key: `ExchangeAuthFailed: bybit 10003: API key is invalid.` `trading-worker` restart liên tục;
  `make trading-smoke` = `1 passed, 2 errors` (chỉ test G2 "worker và Temporal chết" chạy được).
- Chưa chạy `via=telegram` (chờ bot token mới).
- Chưa đẩy nhánh, chưa có CI trên GitHub (chờ Khánh đồng ý push).
- Hai test vòng thật **chưa từng chạy qua bước preflight**: phần duyệt, đóng, release trong đó có thể còn lỗi
  của chính test. Đọc chúng như code chưa kiểm.

## History replay

`services/trading/tests/workflow/histories/`, ghi bằng `tests/support/record_histories.py` (lệnh ở docstring).

| File | Nguồn |
|---|---|
| `trade_v1_open.json` | source: test env — replace with real after valid key |
| `trade_v1_declined.json` | source: test env — replace with real after valid key |
| `trade_v1_stale.json` | source: test env — replace with real after valid key |
| `kill_switch_v1.json` | source: test env — replace with real after valid key |
| `scan_v1.json` | source: test env — replace with real after valid key |
| `sync_v1_closed.json` | source: test env — replace with real after valid key |

"test env" = use case và activity thật, `FakeExchange`, journal trong bộ nhớ, time-skipping server; chỉ core là giả.
Không có history "real": worker dừng ở preflight nên không workflow nào của nó chạy được. Kill switch đang
`Running` trên dev (`trading.kill-switch.93ce333e-…`) chưa xong nên không thu được.

Thay bằng history thật: `make temporal-history wf=<id> out=…`, rồi **xoá** file test env cùng tên. Sau đó không sửa nữa.

## Chỗ dễ vấp

- Payload trong history là base64: `grep` không thấy bí mật. `tests/support/history_secrets.py` giải mã rồi quét
  (tên biến, header, chữ ký 64 hex, chuỗi hình dạng key 18/36 ký tự, JWT, đường dẫn `/home/`). Quét theo hình dạng,
  không so với giá trị key thật.
- History thật mang `identity` = `pid@hostname`. Bản test env đặt `history-capture`; bản thật thì quét trước khi commit.
- Replay so thứ tự lệnh. Đổi chỗ `mark_open` và `send_notification` trong `TradeWorkflow._verify` thì:
  `[TMPRL1100] Nondeterminism error: Activity type of scheduled event 'mark_open' does not match activity type of activity command 'send_notification'`.
- `make smoke` bỏ qua `test_testnet_round_trip.py` (nó đặt lệnh). CI không bao giờ chạy `trading-worker`.
- E2E **để kill switch ở trạng thái bật**. CI dùng DB mới nên không sao; máy dev thì chỉ release được khi worker
  đã lưu snapshot sạch. Vì vậy smoke `test_trading_health_through_gateway` không còn đòi `halted=false`.
- E2E dừng container `temporal` để lấy đúng nhánh 503, rồi bật lại.
- `make e2e-seed-trading` để lại 2 dòng `e2e_seed` trong nhật ký dev (lệnh `closed` tính vào số lệnh trong ngày).
  Seed không đụng `halt_state` và `account_snapshot`.

## Số đo (2026-12-23, xem ADR-004 và `learn/harness.md`)

- `trading` 111.7 MiB sau smoke: trần nâng 128 → 160 MiB.
- `trading-worker`: **số của bản thế thân** (cùng image và import, worker Temporal trên queue rỗng, 1 connection DB,
  không client sàn) 109.6 MiB, trần 160. Đo lại bằng worker thật khi có key.

## Trạng thái dev để lại

Stack đã `make down` (giữ dữ liệu). DB dev: kill switch **bật** (halt `93ce333e…`), `trading.kill-switch.93ce333e-…`
đang `Running`; khi worker chạy được nó sẽ huỷ lệnh và đóng vị thế testnet. Nhật ký có 2 dòng seed, chưa có snapshot.
