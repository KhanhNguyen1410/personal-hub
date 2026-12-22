# P3 Task 3: client credentials và `ServiceTokenProvider`

## Cách dùng
- `make setup`: thêm `HUB_SERVICE_SECRET_LEARNING_WORKER`, `HUB_SERVICE_SECRET_TELEGRAM_BOT` vào `.env` nếu thiếu (chỉ
  in tên biến). Chạy lại không đổi giá trị cũ.
- `make up` rồi `make seed-service-clients`: đăng ký `learning-worker` (`approval:create approval:read notify:send`),
  `telegram-bot` (`approval:read approval:decide`). Chạy lại = đặt lại secret và scope; **không** bật lại client đã tắt.
- Tắt client (chưa có lệnh): `UPDATE core.service_clients SET disabled_at = now() WHERE client_id = '...'`.
- Service gọi service (Task 6, 7):

```python
settings = ServiceClientSettings()  # HUB_SERVICE_CLIENT_*
tokens = ServiceTokenProvider(http, settings)  # một instance mỗi tiến trình
client = httpx.AsyncClient(auth=ServiceTokenAuth(tokens), timeout=5)
```

  Compose của worker/bot map `HUB_SERVICE_CLIENT_CLIENT_SECRET: ${HUB_SERVICE_SECRET_<CLIENT>}`.

## Chỗ dễ sai
- Endpoint đọc form bằng `urllib.parse` (không có `python-multipart`); `fastapi.Form` sẽ lỗi lúc import.
- Thêm router Traefik mới cho `core` thì phải loại `/api/core/v1/auth/token` như hai router hiện có.
- `sub` của service là `client:<id>`, không phải UUID: endpoint cần user phải parse UUID và trả 401 khi lỗi (như
  `/v1/me`). Service token không có `hub:read` nên `/v1/me` trả 403 trước khi tới đó.
- Lỗi `ServiceTokenRejected` (400/401 từ `core`) là lỗi cấu hình: đừng retry. `ServiceTokenUnavailable` (mạng, 5xx,
  429, body hỏng) mới retry được.
- Token request đặt `auth=NO_AUTH`: client có `auth=ServiceTokenAuth` mặc định vẫn dùng được làm `http` của provider.
- `ServiceTokenAuth` chỉ chạy với `AsyncClient`; `httpx.Client` ném `TypeError`.

## Lệch so với plan
- `invalidate(token: str | None = None)`: thêm tham số tuỳ chọn để 401 đến muộn không xoá token mới.
- Thêm lỗi `invalid_request` (400) cho form hỏng, tham số lặp, body không phải form.
- Lỗi OAuth đặt ở `adapters/http/token.py` (`install_token_problems`), không có `adapters/http/problems.py`.
- `IssuedAccessToken` có thêm `scopes` để endpoint trả `scope`.
- Audit thêm `service_token_issued` khi cấp thành công.
