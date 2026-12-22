# P3 Task 1: health router và Dockerfile dùng chung

## Cách dùng
- Health: `hub_common.web.health.health_router(checks={...}, timeout_seconds=...)`. Mỗi check là
  `async def () -> None`, báo hỏng bằng `ReadinessError`. Check DB có sẵn: `hub_common.db.database_check(engine)`.
- `GET /health/ready`: 200 `{"status":"ok","checks":{"database":"ok"}}`; hỏng thì 503 problem+json
  `urn:hub:problem:not-ready` kèm thành viên mở rộng `checks` (RFC 9457 §3.2) chỉ ghi tên check `ok`/`fail`.
- Các check chạy song song (`asyncio.gather`), mỗi check có timeout riêng; quá timeout tính là `fail`.
- Image: `deploy/docker/service.Dockerfile`, `args.SERVICE` = thư mục dưới `services/` (`core`, `learning`,
  `telegram_bot`), `args.DATA_DIR` nếu cần thư mục do user `app` sở hữu cho named volume. Image **không có CMD**:
  Compose phải đặt `command:` (uvicorn) cho mọi service dùng image này.
- Registry: `core` mount cả thư mục `deploy/` vào `/deploy:ro`; `HUB_CORE_REGISTRY_FILE=/deploy/<file>`.

## Chỗ dễ sai
- Check ném exception khác `ReadinessError`/`TimeoutError` là bug của check → 500, không phải 503. Cố ý: không bắt
  `Exception` chung (CLAUDE.md "bắt exception cụ thể").
- `COPY --parents` (BuildKit) giữ đường dẫn khi COPY bằng glob; COPY glob thường làm phẳng mọi file vào một chỗ.
  Docker 29 chạy được không cần dòng `# syntax=`.
- `--package hub-${SERVICE}` với `telegram_bot` cho ra `hub-telegram_bot`; uv chuẩn hoá theo PEP 503 nên khớp
  `hub-telegram-bot`.
- Service không có DB: Dockerfile chỉ chép `alembic.ini`/`migrations` nếu có, không lỗi khi thiếu.
- `NotReadyError` của `core`/`learning` đã xoá (không còn ai ném); slug `not-ready` giờ do `hub_common` trả.

## Bind mount một file (dời từ Task 0)
- Gốc lỗi: mount một file bind theo inode; `git checkout` ghi file thành inode mới, Docker Desktop (WSL) giữ inode cũ
  nên `core` restart báo "no such file". Mount thư mục thì entry trong thư mục được đọc lại mỗi lần mở.
- Kiểm (log `.superpowers/sdd/plan-p3/t1-mount.log`): inode 32109 → checkout `7d4d293` → quay lại `p3-engine`,
  inode 22786; `docker compose restart core` → healthy, `/health/ready` 200, `/deploy/registry.yaml` thấy inode mới.
- Còn mount một file ở chỗ khác (ngoài phạm vi task): `provision-db.sh` (postgres), `demo/nginx.conf`,
  `demo/manifest.json`, `traefik/traefik.yaml`. Cùng rủi ro nếu file đó khác giữa hai nhánh.

## Giới hạn
- `core` thấy cả `deploy/` (compose, traefik, demo) ở chế độ chỉ đọc. Không có secret trong đó (chỉ tham chiếu biến
  `${...}`), nhưng thêm secret vào `deploy/` thì phải tách registry ra thư mục riêng.
- Test health ở hai service giữ một test wiring (DB chết → `checks.database == "fail"`); hành vi probe test ở `hub_common`.
