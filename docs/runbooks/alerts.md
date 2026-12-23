# Runbook: cảnh báo

Cảnh báo đi Loki/Prometheus → Alertmanager → bot Telegram riêng (ADR-018). Link trong tin là `127.0.0.1`, chỉ mở được trên máy đang
chạy stack. Đăng nhập Grafana: `make grafana`.

## Tạo bot và lưu token (Khánh làm; Claude không đọc hai file này)

1. BotFather → `/newbot` (bot riêng, không dùng chung với `telegram-bot`). Mở chat với bot mới, bấm **Start**.
2. Chat id của chat riêng giống `HUB_TELEGRAM_CHAT_ID` trong `.env`.
3. Lưu, không để vào shell history:
   ```
   umask 077
   read -rs v && printf %s "$v" > var/secrets/alertmanager_bot_token
   read -r v && printf %s "$v" > var/secrets/alertmanager_chat_id
   ```
4. `make up profile="... observability"`, rồi `make alert-test`: tin `ManualTest` tới trong khoảng 15 giây.

- Thiếu một trong hai file thì `make up` với `observability` dừng và nêu tên file. Đừng gọi thẳng `docker compose up`: Docker sẽ
  tạo **thư mục** của root trùng tên file, phải xoá bằng `sudo rmdir` rồi mới lưu được token.
- `permission denied` ở `/run/secrets`: đặt `HUB_ALERTMANAGER_UID` trong `.env` bằng `id -u`.
- Tin không tới: `docker compose ... logs alertmanager`. `401` là token sai; `chat not found` là chưa bấm Start hoặc sai chat id.
- Đổi token: `/revoke` ở BotFather, ghi lại file, rồi `make up` lại với `--force-recreate` cho `alertmanager`.

## Tắt tạm một cảnh báo

```
docker compose --env-file .env -f deploy/compose/compose.yaml -f deploy/compose/observability.yaml exec alertmanager \
  amtool silence add alertname=SyncStale --duration=2h --comment="đang sửa" --alertmanager.url=http://127.0.0.1:9093
```
Silence nằm trong RAM: khởi động lại `alertmanager` là mất.

## ErrorWithRequestId

- **Nghĩa:** một dòng log `error`/`critical` có `request_id`. Tin tiếp theo của cùng service và activity tới sau ít nhất 30 phút; alert giữ 35 phút,
  nên tin có thể nhắc cả lỗi đã báo, và chỉ liệt kê 5 lỗi (không theo thời gian).
- **Xem trước:** link trong tin: log mọi service của request đó, rồi trace; tìm dòng `error` đầu tiên theo thời gian.
- **Xử lý:** theo `event`. `activity_failed`: Temporal đã hết lượt thử, xem workflow trên Temporal UI (`make engine-ui`). Lệnh `unknown`
  của trading: `docs/runbooks/trading-testnet.md`, mục "Gỡ một lệnh `unknown`".

## ErrorWithoutRequestId

- **Nghĩa:** lỗi ngoài mọi request: thường là `process_crashed` lúc khởi động. Chỉ tính log của service mình
  (có trường `event`); lỗi của Temporal và Traefik không báo ở đây.
- **Xem trước:** Explore → Loki → `{service_name="<service>"} | json | event!="" | level=~"error|critical"`.
- **`library_error:<logger>`:** lỗi do thư viện ghi; nội dung ở trường `message` của dòng log.
- **Xử lý:** `process_crashed` thường là thiếu biến môi trường, sai key, hoặc Temporal/core chưa lên; dòng log có traceback.

## TargetDown

- **Nghĩa:** Prometheus không gọi được `/metrics` của một process trong 1 phút. Cổng `temporal` chết riêng là lõi SDK chưa chạy.
- **Xem trước:** `docker ps -a` (Restarting? Exited?), `docker logs <container>`.
- **Xử lý:** `trading-worker` chết thì **vị thế đang mở vẫn có SL trên sàn**, nhưng không ai đồng bộ và kill switch không chạy được:
  bật lại trước, tìm nguyên nhân sau. Cố ý tắt một service thì chạy `make up` với profile mới để bỏ nó khỏi danh sách.

## ObservabilityDown

- **Nghĩa:** một container quan sát hoặc `gateway` không trả lời 5 phút. Ứng dụng vẫn chạy, nhưng cảnh báo khác có thể không tới:
  Loki chết thì hai alert `ErrorWith…` im lặng.
- **Xem trước:** `docker ps -a`, `docker inspect -f '{{.State.OOMKilled}}' <container>`.
- **Xử lý:** OOM thì xem số đo ở `docs/notes/p5/task-04-stack.md` rồi chia lại trần trong tổng 1536 MiB.

## SyncStale

- **Nghĩa:** `trading-worker` sống nhưng hơn 5 phút chưa đồng bộ được tài khoản. Số dư và vị thế trên Hub đã cũ.
- **Xem trước:** có `ErrorWithRequestId` của `sync_account` không? Có thì sàn hoặc key lỗi. Không có thì xem `temporal` và Schedule của sync.
- **Xử lý:** kiểm vị thế trực tiếp trên sàn trước khi quyết định gì về tiền.

## GatewayErrors

- **Nghĩa:** hơn 5% request tới một service trả 5xx trong 5 phút, và có hơn 5 request lỗi.
- **Xem trước:** 502/504 là service không trả lời (thường kèm `TargetDown`); 500 thì có `ErrorWithRequestId` tương ứng.
- **Xử lý:** theo cảnh báo đi kèm.
