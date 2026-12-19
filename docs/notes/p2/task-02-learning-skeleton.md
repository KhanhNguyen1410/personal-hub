# P2 Task 2: khung service `learning`

## Mọi file phải sửa khi thêm một service (đầu vào của skill `/new-service`, Task 9)
Tạo mới trong `services/<svc>/`: `CLAUDE.md` (≤ 60 dòng, có test canh), `pyproject.toml` (`hub-<svc>`),
`Dockerfile`, `alembic.ini`, `migrations/{env.py,script.py.mako,versions/0001_baseline.py}`,
`src/<svc>/{settings,bootstrap}.py`, `domain/errors.py`, `adapters/http/{health,manifest,problems}.py`, `py.typed`,
`tests/{support,unit,integration,smoke}`.

Sửa ở ngoài service:
1. `pyproject.toml` gốc: `[tool.uv.sources]`, dev group, `mypy_path` (src và tests/support), `pythonpath` (tests/support).
2. `uv.lock` (`uv lock`).
3. `.importlinter`: `root_packages`, hai contract layers/pure, `no-test-helpers-in-production`, `services-are-independent`.
4. `services/*/Dockerfile` của **mọi** service: `COPY services/<svc>/pyproject.toml ...` (thiếu thì build hỏng).
5. `deploy/compose/compose.yaml`: `<svc>-migrate` và `<svc>` (profile, role DB, `HUB_AUTH_*`).
6. `deploy/traefik/dynamic/middlewares.yaml` (`strip-<svc>`) và `routes.yaml` (router + service).
7. `deploy/registry.yaml` và `deploy/registry.e2e.yaml`; **restart `core`** (registry chỉ đọc lúc khởi động).
8. `Makefile`: scope của `seed-dev-user`, profile của `e2e-up`, help của `up`.
9. `.env.example`: biến mới (`HUB_<SVC>_*`); role DB đã có sẵn trong `HUB_DB_SERVICES`.
10. `.github/workflows/ci.yml` (`make up profile=...`) và `tools/hub_tools/tests/unit/test_ci_workflow.py`.
11. `docs/`: ADR nếu có quyết định mới; `docs/learn/`, `progress.md`.

## Ghi chú
- Cổng `JWKSClient` lạnh: 1 s giữa hai lần thử khi chưa có khoá nào (`cold_retry_seconds`), 30 s khi đã có khoá.
- `ping.py` là file ngoài danh sách của plan (plan để `/v1/ping` ở đâu không nói); Task 3 xoá nó.
- `make down` giờ dùng `--profile "*"`, nếu không container thuộc profile (`web`, `learning`, `e2e`) bị bỏ sót.
