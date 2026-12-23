# telegram-bot

## Việc của service
Giữ bot token (chỉ service này, ADR-011). Gửi tin `core` nhờ (`POST /v1/messages`, scope `telegram:send`), gắn hai nút
Duyệt/Từ chối khi có `approval_id`. Nhận bấm nút bằng long polling và gọi API duyệt của `core` bằng service token
`client:telegram-bot`. Không DB, không migration, không manifest, không route ở gateway, không publish cổng.

Lệnh `/kill` (chỉ chat chủ): nút xác nhận (`kill:<nonce>`, 60 s, một lần, trong bộ nhớ) → `POST /v1/kill-switch`
của `trading` bằng cùng service token (scope `trading:kill`, P4).

## Bản đồ file
- `domain/`: `callbacks.py` (`ap:<32 hex>:<a|r>`, ≤ 64 byte), `errors.py` (cây `TelegramBotError`).
- `application/`: `ports.py` (`ApprovalApi`, `TradingApi`, `Messenger`), `decide.py` (`HandleDecisionCallback`),
  `kill.py` (`RequestKill`, `ConfirmKill`); mỗi file giữ bảng câu hiển thị của nó. `domain/kill.py`: nonce.
- `adapters/`: `core_api.py` (`CoreApprovalApi`), `trading_api.py` (`TradingKillApi`), `http/messages.py`, `telegram/{bot,messenger}.py` (aiogram).
- `bootstrap.py`: FastAPI + `Polling` (task trong lifespan); `__main__.py` chạy uvicorn.
- Test: `tests/unit` (fake ở `tests/support/bot_fakes.py`), `tests/integration` (Bot API giả `support/fake_bot_api.py`).

## Lệnh riêng
- `make test s=telegram_bot` (không cần Docker).
- `make up profile="web learning engine telegram"`: cần `HUB_TELEGRAM_BOT_TOKEN`, `HUB_TELEGRAM_CHAT_ID` trong `.env`.
- `make telegram-smoke` (và `id=<uuid>` để gửi lại): vòng thật qua Telegram.

## Bất biến không được phá
- Chat khác `HUB_TELEGRAM_CHAT_ID`: log `telegram_foreign_chat`, không trả lời, **không gọi core**.
- `callback_data` chỉ nhận đúng dạng `encode_callback` tạo ra; sai → "Nút không hợp lệ", không bao giờ 500.
- Kênh quyết định do `core` lấy từ token (`client:telegram-bot`), bot không gửi kênh.
- Token bot không vào log hay `repr` (`SecretStr`).

## Chỗ dễ sai
- `date: 0` trong `message` nghĩa là `InaccessibleMessage` (tin quá cũ): không sửa được, chỉ `answer`.
- aiogram 3.34 đòi đủ cờ trong `getMe` (fake phải trả `BOT_FLAGS`); `getMe` lỗi thì `start_polling` dừng → ready 503.
- Lỗi mạng khi `getUpdates`: aiogram tự thử lại mãi (ready vẫn 200). Chỉ khi task polling kết thúc mới 503.
- aiogram chặn `pydantic<2.15`, `aiohttp<3.15`: nâng pydantic của repo phải chờ aiogram.
- `core` chỉ gọi bot khi `make up` có profile `telegram` (biến `HUB_CORE_TELEGRAM_URL`): tên không phân giải tốn ~8 s DNS.
