---
name: new-service
description: Thêm một service mới (vd `trading`) vào Personal Hub theo đúng thứ tự, kèm mọi file ngoài service phải sửa. Chỉ chạy khi người dùng gõ /new-service <tên>.
disable-model-invocation: true
---

# Thêm service `<svc>`

Nguồn: `docs/notes/p2/task-02-learning-skeleton.md`, đối chiếu `git show --stat 7d4d293` (commit `feat(learning): add the service skeleton behind the gateway`; nếu hash chết sau squash thì tìm theo tiêu đề). Mẫu để chép: `services/learning/`.
Nếu người dùng chỉ yêu cầu "liệt kê", chỉ in danh sách file tạo và sửa, không ghi gì.

## A. Tạo mới trong `services/<svc>/`
1. `CLAUDE.md` (≤ 60 dòng, có test canh), `pyproject.toml` (tên `hub-<svc>`), `alembic.ini`. **Không** tạo Dockerfile riêng: dùng `deploy/docker/service.Dockerfile` (B.3).
2. `migrations/{env.py,script.py.mako,versions/0001_baseline.py}`.
3. `src/<svc>/{__init__,settings,bootstrap}.py`, `py.typed`, `domain/errors.py` (cây exception riêng).
4. `src/<svc>/adapters/http/{manifest,problems}.py` (+ `__init__.py` cho mọi package, kể cả `application/`). Health: `bootstrap.py` gắn `hub_common.web.health.health_router(checks={"database": database_check(engine)}, ...)`, không viết lại.
5. `tests/{support,unit,integration,smoke}`: `integration/{conftest,test_auth,test_migrations}.py`, `unit/{test_health,test_manifest}.py` (test_health chỉ kiểm wiring: DB chết → 503 với `checks.database == "fail"`), `smoke/test_<svc>_through_gateway.py`, `support/<svc>_api.py`.

## B. Sửa ngoài service
1. `pyproject.toml` gốc: `[tool.uv.sources]`, dev group, `mypy_path` (src và `tests/support`), `pythonpath` (`tests/support`). Rồi `uv lock`.
2. `.importlinter`: `root_packages`, hai contract layers/pure, `no-test-helpers-in-production`, `services-are-independent`.
3. Dockerfile: không sửa gì. `deploy/docker/service.Dockerfile` chép mọi `services/*/pyproject.toml` bằng `COPY --parents`. Service không có DB thì không cần `alembic.ini`/`migrations` (Dockerfile chỉ chép cái có).
4. `deploy/compose/compose.yaml`: `<svc>-migrate` và `<svc>` với `build.dockerfile: deploy/docker/service.Dockerfile`, `args.SERVICE: <thư mục dưới services/>` (thêm `DATA_DIR` nếu có named volume), `command:` uvicorn (image không có CMD), profile, role DB, `HUB_AUTH_*`.
5. `deploy/traefik/dynamic/middlewares.yaml` (`strip-<svc>`) và `routes.yaml` (router + service).
6. `deploy/registry.yaml` và `deploy/registry.e2e.yaml`; **restart `core`** (registry chỉ đọc lúc khởi động).
7. `Makefile`: scope của `seed-dev-user`, profile của `e2e-up`, help của `up`.
8. `.env.example`: biến `HUB_<SVC>_*` (role DB đã có trong `HUB_DB_SERVICES`; thiếu thì thêm).
9. `.github/workflows/ci.yml` (`make up profile=...`) và `tools/hub_tools/tests/unit/test_ci_workflow.py`.
10. Docs: ADR nếu có quyết định mới, `docs/learn/`, `docs/progress.md`, `docs/notes/pX/task-NN-*.md`.
11. Quan sát (P5): `deploy/compose/observability.yaml` thêm service và `<svc>-migrate` với `logging: *fluentd`; service có thêm env
    `<<: *observed` (worker Temporal: `*observed-worker`) và `HUB_OBS_SERVICE_NAME`. `bootstrap.py`/`worker.py` gọi
    `observe_process` / `observe_app` (`hub_common.observe`). Thêm profile vào `PROCESSES` ở
    `tools/hub_tools/src/hub_tools/monitoring_targets.py`; thiếu thì Prometheus không kéo metric và không có cảnh báo `TargetDown`.
    `.importlinter`: cấm `opentelemetry`, `prometheus_client` ở `domain/` và `application/`.

## C. Cố ý không có trong danh sách
- `libs/hub_common/auth/*` và test của nó (commit Task 2 sửa để JWKS lạnh trả 503): sửa một lần cho lib dùng chung, service mới không phải đụng.
- `docs/adr/003-own-auth.md`: quyết định đã ghi, chỉ thêm khi service mới có quyết định mới.
- `ping.py`: phần dựng tạm của Task 2, đã xoá; đừng chép.

## C2. Service không có DB (vd `telegram_bot`, P3 Task 6)
Bỏ: `alembic.ini`, `migrations/`, `<svc>-migrate`, role và `HUB_DB_*`, `manifest.py`, menu, route Traefik, registry,
smoke qua gateway. Health check là thứ service thật sự cần (vd `polling`), test của nó có thể cần server giả nên đặt ở
`integration`. Vẫn giữ: `pythonpath`/`mypy_path`, `.importlinter` (layers, domain thuần, independence, no-test-helpers),
`CLAUDE.md`, compose có `healthcheck`, ADR. Chi tiết: `docs/notes/p3/task-06-telegram-bot.md`.

## D. Kiểm tra
`make check`, `make up profile="web <svc>"`, `make smoke`, `make down`.
Token thật của `core` phải được `<svc>` chấp nhận qua gateway; import-linter 0 broken.

## E. Phần còn chép tay (P4)
P3 Task 1 đã rút health router và Dockerfile (lần 3 tính cả `telegram-bot`). Phần DB (`migrations/env.py`, fixture integration) mới lặp 2 lần; `trading` (P4) là lần 3: rút vào `libs/` theo spec §10.6 trước khi chép tiếp.
