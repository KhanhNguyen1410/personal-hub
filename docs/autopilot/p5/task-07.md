model: sonnet

Làm **Task 7** của `docs/plan-p5.md` (đã duyệt), chỉ **bước 1, 2, 3, 6, 7 và 8**. Bỏ bước 4 và 5: chúng cần token thật và cần Khánh; để trống checkbox và ghi
"chờ Khánh" trong `progress.md`.

Lưu ý:
- Bybit và Telegram đều là máy giả của `make obs-up`, chạy ở Compose project `personal-hub-obs`. Chỉ ở project đó mới được bật `trading-worker`, với
  key giả, và mới được release kill switch.
- Trước khi bật worker, kiểm `docker compose config` của stack đó: `HUB_TRADING_BYBIT_BASE_URL` phải là host nội bộ. Không chắc thì dừng.
- `hub_tools.alert_secrets` chạy trong `make up`; `make obs-up` phải tự tạo file giả ở `var/obs-smoke/` và trỏ `HUB_ALERT_SECRETS_DIR` tới đó.
- Bước 6: số đo sau 30 phút chạy nền là yêu cầu của plan, không rút ngắn.
- Bước 7: viết phần CI và test của nó; CI không chạy được khi chưa push, ghi rõ là chưa kiểm trên GitHub.
- So `trading.halt_state` và `trading.account_snapshot` của DB dev trước và sau, như tiêu chí xong.
