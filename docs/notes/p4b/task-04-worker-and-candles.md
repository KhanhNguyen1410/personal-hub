# P4b / Task 4: worker chạy tài khoản giả, bỏ key, API nến

- `ExchangeAuthFailed` vẫn còn dù không ai ném: `workflows.py` và `ops_workflows.py` nhắc tên nó, mà workflow thì không sửa.
- `preflight` đọc giá mỗi cặp. Mất nguồn giá lúc khởi động → `process_crashed`, Compose khởi động lại (`on-failure`).
- `starting_equity` nay phải đi vào container (`x-trading-settings`); chỉ dùng lúc tạo tài khoản.
- `GET /v1/candles` là đường duy nhất process API đi ra ngoài: cặp ngoài cấu hình → 422 trước khi gọi, cache 3 giây, request trùng
  dùng chung một lần gọi (`asyncio.shield` để người bỏ đi không huỷ của người khác), câu trả lời cũ bị xoá khỏi RAM.
- `kill_cancel_all` không còn gọi mạng. Muốn thấy kill switch lỗi vì sàn thì phải **có vị thế**: `kill_scan` cần giá.
- Máy giả `bybit_server.py` dựng nến 1 phút từ nhật ký giá (`POST /__price`), nhớ mọi request không phải `GET /v5/market/*` và
  đếm request có chữ ký; `obs-smoke` đòi cả hai bằng 0.
- Khánh tự xoá `bybit_api_key`, `bybit_api_secret` trong `var/secrets/` và xoá key trên trang testnet (runbook `trading-paper.md`).

## Test đã xoá, vì code nó kiểm đã bị xoá

| File | Kiểm gì | Phần còn giá trị nằm ở đâu |
|---|---|---|
| `test_bybit_client.py` | ký, gửi, span của `BybitClient` | span, không gửi `traceparent`: `test_market_data.py` |
| `test_bybit_errors.py` | mã lỗi khi đặt/đóng lệnh thật | lỗi đọc giá: `test_market_data.py`; lệnh: `test_paper_store.py` |
| `test_bybit_exchange.py` | đặt, đóng, tra lệnh, số dư qua API private | nến, instrument: `test_market_data.py`; hành vi port: `tests/contract` |
| `test_bybit_recorder.py` | `record-fixtures` | không còn lệnh này |
| `test_bybit_credentials.py`, `test_signing.py` | file secret, chữ ký | không còn |
| `test_secrets_never_leak.py` | key không lộ | phần chặn host thật và quét fixture chuyển sang `test_no_exchange_key.py` |
| `test_compose_secrets.py` | chỉ worker có secret | `test_no_exchange_key.py`: không service nào có |
| `test_smoke_guard.py`, `test_testnet_round_trip.py` | smoke trên testnet | `make paper-smoke` (Task 6), chỉ chạy trên project `personal-hub-obs` |
| một phần `test_settings`, `test_compose_worker`, `test_obs_stack`, `test_ci_workflow` | `bybit_environment`, secret Bybit, `trading-smoke` | không còn |
