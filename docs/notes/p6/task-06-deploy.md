# Task 6: deploy tự động và rollback

Cách dùng, cách cài, xử lý sự cố: `docs/runbooks/deploy-staging.md`.

## Hợp đồng với `staging.yaml` (Task 3 phải làm đúng)

Trong bản phát hành, dưới `/deploy`:

| File | Nội dung |
|---|---|
| `compose/compose.yaml`, `compose/staging.yaml` | ghép theo thứ tự này. Script luôn truyền `--project-name personal-hub-staging` |
| `compose/staging.env` | **mới, phải có**: giá trị không bí mật (`HUB_DB_NAME`, `HUB_DB_SERVICES`, cổng, origin, issuer...) và `COMPOSE_PROFILES=web,learning,engine,trading,trading-worker` |
| `staging.json` | đã có: đường dẫn phải kiểm qua tên miền và service client. Thêm router công khai thì thêm ở đây, test sẽ nhắc |
| `secrets/staging.enc.yaml` | của Task 4 |

- Biến script đặt: `HUB_IMAGE_CORE`, `HUB_IMAGE_LEARNING`, `HUB_IMAGE_TRADING`, `HUB_IMAGE_TELEGRAM_BOT`, `HUB_IMAGE_WEB`, `HUB_IMAGE_LANDING`
  (tên trong manifest viết hoa, `-` thành `_`); `HUB_CORE_KEYS_HOST_DIR` = thư mục chứa `<kid>.pem` 0400, uid 10001; và mọi tên trong mục `env` của file bí mật.
- **Mọi** `image:` sau khi ghép phải có `@sha256:`, kể cả Postgres, Traefik, Temporal. Thiếu một cái thì deploy dừng trước khi đổi gì. Bỏ `build` bằng `!reset null`.
- Job chạy một lần phải giữ `restart: "no"` và có label `hub.deploy.step`:
  - `migrate`: `core-migrate`, `learning-migrate`, `trading-migrate`, `temporal-schema`. Chỉ chạy khi lên bản mới, sau khi Postgres healthy.
  - `setup`: `temporal-namespace`. Chạy mỗi lần khởi động, **cả lúc rollback**, nên phải lặp lại được.
- Service nào `depends_on` một job `setup` thì chạy đợt sau, khi `core` đã lên và client đã đăng ký. `depends_on` khác không có tác dụng (`--no-deps`).
- `core`: `${HUB_CORE_KEYS_HOST_DIR:?}:/keys:ro` và `HUB_CORE_STRICT_KEY_PERMISSIONS=true`. Bỏ được secret của service client khỏi env của `core`: script truyền lúc `docker exec`.
- `postgres`: giữ tên service, volume `postgres_data`, mount `./postgres` vào `/docker-entrypoint-initdb.d` và env của `provision-db.sh`.
- Service nào dừng khi máy chủ của người khác không trả lời thì thêm label `hub.deploy.optional: "true"`: bật sau cùng, không chờ, hỏng thì chỉ nhắn tin.
- **Không dùng `restart: always`**, chỉ `unless-stopped` hoặc `on-failure`: `always` tự bật lại sau reboot, giữa lúc đang bảo trì để khôi phục.
- Không đặt `container_name`: backup và deploy tìm `<project>-postgres-1`, `<project>-core-1`.

## Lưu ý
- Phần đầu file (`update`, `deploy`, `rollback`) chỉ quyết định, test bằng `Host` giả. `DockerHost` làm việc thật.
- `make rollback` không chạy job migration: Alembic của bản cũ gặp revision mới trong DB thì báo lỗi, nên không được để Compose tự đi theo `depends_on`.
- Mỗi bản có thư mục riêng, đường dẫn mount đổi, nên **mỗi lần deploy đều tạo lại Postgres, Temporal, Traefik**: gián đoạn khoảng nửa phút.
- `docker compose config --no-interpolate --images` hỏng khi `ports` có biến. Vì vậy lúc liệt kê image, bí mật được thay bằng chữ giữ chỗ (tên đọc từ file mã hoá).
- Nháy đơn trong env file của Compose không chứa được `\` đứng ngay trước `'` hoặc ở cuối giá trị. Gặp thì script từ chối và nói tên biến; chọn giá trị khác.
- Image bên thứ ba (Postgres...) của bản cũ không tự xoá; chỉ image của Hub được dọn.
- Khởi động lại máy: Docker bật `core` trước timer và tự tạo thư mục khoá rỗng trong `/run`. Vì vậy "bí mật đã có" được xét theo file `env`, không theo
  thư mục, và `core` được tạo lại sau khi giải mã.

## Chưa kiểm
- VPS, máy ảo, systemd chạy thật (mới `systemd-analyze verify`), GHCR thật, khoá age và tin Telegram thật, SSH, `sudo`, reboot thật (test chỉ dừng
  container và xoá thư mục bí mật), stack staging thật (test dùng Compose nhỏ và `core` giả; Postgres, `provision-db.sh`, backup, `sops`, `age` là thật).
