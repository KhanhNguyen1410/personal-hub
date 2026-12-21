---
name: new-service
description: Thêm một service mới (vd `trading`) vào Personal Hub theo đúng thứ tự, kèm mọi file ngoài service phải sửa. Chỉ chạy khi người dùng gõ /new-service <tên>.
disable-model-invocation: true
---

# Thêm service `<svc>`

Nguồn: `docs/notes/p2/task-02-learning-skeleton.md`, đối chiếu `git show --stat 7d4d293` (commit `feat(learning): add the service skeleton behind the gateway`; nếu hash chết sau squash thì tìm theo tiêu đề). Mẫu để chép: `services/learning/`.
Nếu người dùng chỉ yêu cầu "liệt kê", chỉ in danh sách file tạo và sửa, không ghi gì.

## A. Tạo mới trong `services/<svc>/`
1. `CLAUDE.md` (≤ 60 dòng, có test canh), `pyproject.toml` (tên `hub-<svc>`), `Dockerfile`, `alembic.ini`.
2. `migrations/{env.py,script.py.mako,versions/0001_baseline.py}`.
3. `src/<svc>/{__init__,settings,bootstrap}.py`, `py.typed`, `domain/errors.py` (cây exception riêng, có `NotReadyError`).
4. `src/<svc>/adapters/http/{health,manifest,problems}.py` (+ `__init__.py` cho mọi package, kể cả `application/`).
5. `tests/{support,unit,integration,smoke}`: `integration/{conftest,test_auth,test_migrations}.py`, `unit/{test_health,test_manifest}.py`, `smoke/test_<svc>_through_gateway.py`, `support/<svc>_api.py`.

## B. Sửa ngoài service
1. `pyproject.toml` gốc: `[tool.uv.sources]`, dev group, `mypy_path` (src và `tests/support`), `pythonpath` (`tests/support`). Rồi `uv lock`.
2. `.importlinter`: `root_packages`, hai contract layers/pure, `no-test-helpers-in-production`, `services-are-independent`.
3. `services/*/Dockerfile` của **mọi** service: thêm `COPY services/<svc>/pyproject.toml ...` (thiếu thì build hỏng).
4. `deploy/compose/compose.yaml`: `<svc>-migrate` và `<svc>` (profile, role DB, `HUB_AUTH_*`).
5. `deploy/traefik/dynamic/middlewares.yaml` (`strip-<svc>`) và `routes.yaml` (router + service).
6. `deploy/registry.yaml` và `deploy/registry.e2e.yaml`; **restart `core`** (registry chỉ đọc lúc khởi động).
7. `Makefile`: scope của `seed-dev-user`, profile của `e2e-up`, help của `up`.
8. `.env.example`: biến `HUB_<SVC>_*` (role DB đã có trong `HUB_DB_SERVICES`; thiếu thì thêm).
9. `.github/workflows/ci.yml` (`make up profile=...`) và `tools/hub_tools/tests/unit/test_ci_workflow.py`.
10. Docs: ADR nếu có quyết định mới, `docs/learn/`, `docs/progress.md`, `docs/notes/pX/task-NN-*.md`.

## C. Cố ý không có trong danh sách
- `libs/hub_common/auth/*` và test của nó (commit Task 2 sửa để JWKS lạnh trả 503): sửa một lần cho lib dùng chung, service mới không phải đụng.
- `docs/adr/003-own-auth.md`: quyết định đã ghi, chỉ thêm khi service mới có quyết định mới.
- `ping.py`: phần dựng tạm của Task 2, đã xoá; đừng chép.

## D. Kiểm tra
`make check`, `make up profile="web <svc>"`, `make smoke`, `make down`.
Token thật của `core` phải được `<svc>` chấp nhận qua gateway; import-linter 0 broken.

## E. Lần thứ 3 chép khung (P4)
`learning` là lần 2, `trading` (P4) là lần 3: rút phần chung (health, `migrations/env.py`, fixture integration) vào `libs/` theo spec §10.6 trước khi chép tiếp.
