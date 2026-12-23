# ADR-016: API key sàn là Docker secret (file), chỉ `trading-worker` giữ

- Trạng thái: chấp nhận (2026-12-22, P4 Task 5)
- Được thay một phần bởi [ADR-019](019-paper-trading.md) (2026-12-23): không còn key sàn nào; quyết định này áp dụng lại khi có Live.

## Bối cảnh

Key Bybit (key, secret) cho phép đặt lệnh. Spec §4.1: chỉ một process giữ nó. Temporal lưu mọi tham số và kết quả của
workflow/activity vào history, nên key không được đi qua đó; biến môi trường lộ ra ở `docker inspect`.

## Quyết định

- Hai file `var/secrets/bybit_api_key`, `bybit_api_secret` (gitignored, `chmod 600`), khai báo ở khối
  `secrets:` của Compose, gắn **chỉ** vào service `trading-worker` tại `/run/secrets/<tên>`.
- `BybitCredentials` (pydantic-settings) đọc **chỉ** từ thư mục secret, không đọc biến môi trường hay `.env`; giá trị là `SecretStr`.
- Key không bao giờ là tham số hay kết quả của workflow/activity, không vào log (processor `redact_secrets` che các khoá tên
  `secret`, `api_key`, `passphrase`, `authorization`, `sign`), không vào fixture (lệnh ghi và test quét kiểm tra).
- Lỗi từ client chỉ chứa method, path và loại exception, không chứa header ký.
- `trading-worker` có profile riêng (`trading-worker`) để `make up profile="web trading"` và CI chạy được khi chưa có file key.
- Quyền đọc: Compose gắn file với chủ và mode của host (0600), nên container chạy bằng uid của người dùng
  (`HUB_TRADING_WORKER_UID`, mặc định 1000) thay vì user `app` (10001).

## Đường sang P6

P6 chuyển sang SOPS (mã hoá file trong repo, giải mã lúc deploy vào cùng đường dẫn `/run/secrets`). Code đọc không đổi vì nó chỉ
biết thư mục secret.

## Hệ quả

- Ai có quyền Docker trên máy đều đọc được file (`docker exec`); chấp nhận ở demo. Live (P8) cần cách khác.
- Xoay key = thay hai file rồi `docker compose up -d trading-worker`; xem `docs/runbooks/trading-testnet.md`.
