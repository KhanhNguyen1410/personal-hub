# P1 Gateway + Core + Web Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: dùng `superpowers:executing-plans` để làm từng task (không dùng subagent-driven, vì spec §11.7b yêu cầu code ở phiên chính). Mỗi task một phiên. Các bước dùng checkbox (`- [ ]`).

> Trạng thái: **ĐÃ DUYỆT** (18/12/2026). Đang làm: Task 15.

**Goal:** Có gateway TLS, service `core` cấp và xoay token theo §3.4, Hub SPA đăng nhập và dựng menu động từ registry, landing tĩnh có cảnh 3D đơn giản; e2e chạy trong CI.

**Architecture:** Traefik (file provider, không mount Docker socket) nhận mọi request ở `https://localhost:8443`, strip prefix `/api/<svc>` rồi chuyển tới service. `core` là service hexagonal đầu tiên (`domain` ← `application` ← `adapters` ← `bootstrap`), phát hành JWT RS256 và công bố JWKS nội bộ. `hub_common.auth` cho mọi service tự verify token offline. `web` (React SPA, `/hub/`) và `landing` (Astro, `/`) là file tĩnh do nginx phục vụ.

**Tech Stack:** Python 3.15, FastAPI 0.168, uvicorn 0.58, httpx 0.29, PyJWT[crypto] 2.15, argon2-cffi 25.1, structlog 26.1, Alembic 1.20, Traefik v3.8.3, nginx 1.31-alpine, Node 26 LTS, npm workspaces, React 19.3, Vite 8.4, TypeScript 6.0.3, TanStack Query 5.108 / Router 1.171, Vitest 5.1, Testing Library 16.3, msw 3.0, Biome 2.6, Playwright 1.66, Astro 7.5, three 0.187, @react-three/fiber 9.8, @react-three/drei 10.7.

**Spec:** `docs/spec.md` v1.7: §3 (gateway, route, registry, auth), §9 (P1), §10.5–10.7, §11.6–11.7, §12.1, §12.4.

## Global Constraints

- Mọi ràng buộc ở mục "Global Constraints" của `docs/plan-p0.md` vẫn áp dụng (Python 3.15, LF, recipe make là lệnh đơn, cổng bind `127.0.0.1`, `mem_limit`, env tiền tố `HUB_`, comment học tập tiếng Việt).
- Version đã kiểm ngày 18/12/2026 trên PyPI, npm, Docker Hub (ở Tech Stack). Chốt bằng `uv.lock` và `package-lock.json`.
- TypeScript **6.0.3**, không phải 7.x: `@astrojs/check` 0.9.12 chỉ nhận `typescript ^5 || ^6`. Ghi vào ADR-005 (ADR-005 đang ghi 7.0).
- Public origin dev: `https://localhost:8443`. `iss` = `https://localhost:8443/api/core`. `aud` = `hub-api`.
- Access token RS256 15 phút (900 s), có `kid`. Refresh token 7 ngày (604800 s), cookie `hub_refresh; HttpOnly; Secure; SameSite=Strict; Path=/api/core/v1/auth`.
- Manifest: timeout **2 s**, cache **15 s**; SPA hỏi lại registry mỗi **10 s**. Tổng trễ tối đa ≈ 27 s (Khánh chốt 18/12/2026, xem bảng mơ hồ #1).
- `X-Request-Id` do service tạo (middleware `hub_common.web`), không do Traefik (Khánh chốt 18/12/2026, ghi ADR-002).
- Lỗi HTTP theo RFC 9457, `Content-Type: application/problem+json`, field `type`, `title`, `status`, `detail`, `instance`, `request_id`. `type` dạng `urn:hub:problem:<slug>`.
- Service không publish cổng ra host; chỉ Traefik (8080, 8443, dashboard 18080) và Postgres (15432).
- **Không gửi HSTS ở dev**: HSTS trên `localhost` ép HTTPS cho mọi cổng `localhost` của máy. Bật ở P6.
- Khoá ký JWT và private key TLS chỉ nằm trong `var/` (git ignore, deny `Read`). SOPS đến P6.
- Code production không import `hub_common.testing` (contract import-linter). Helper test cần thư viện dev (testcontainers) nằm ở `hub_tools.testing`, không ở `hub_common`.
- Thêm dependency (`uv add`, `npm install`) là lệnh `ask`: Claude nói rõ package và lý do khi hỏi.

## Review Focus

Năm tình huống spec ngầm đòi hỏi và dễ gây lỗi nhất. Mỗi dòng đã có test ở task sở hữu nó.

1. **Hai tab cùng refresh một lúc** (hoặc reload nhanh): không được tự huỷ cả chuỗi rồi đá Khánh ra. BE cho đúng một request thắng (Task 8), FE dùng Web Locks để mọi tab chỉ refresh một lần (Task 11).
2. **`core` chết sau khi service đã cache JWKS**: service vẫn verify được token còn hạn, kể cả khi cache đã quá TTL (stale-if-error, G2). Task 6.
3. **Client tự gửi `X-Forwarded-For` giả**: backoff và audit vẫn dùng IP thật, không bị né backoff. Cấu hình ở Task 5, test smoke ở Task 9.
4. **Token giả mạo**: `alg: none`, HS256 ký bằng public key, thiếu `kid`, `kid` lạ gửi liên tục (ép core bị gọi JWKS dồn dập): đều bị từ chối, refresh JWKS có giới hạn tần suất. Task 6.
5. **Dò username**: sai username và sai mật khẩu trả cùng status, cùng body, cùng chạy argon2 verify. Task 7.

## Quy trình mở và đóng mỗi task

Giống P0 (`docs/plan-p0.md`, mục cùng tên), thêm:

- Viết `docs/learn/p1.md` **trong lúc làm**. Task 6–9 viết thêm vào `docs/learn/p1-auth.md` (spec §3.4).
- File lưu ý: `docs/notes/p1/task-NN-<tên>.md`.
- Chạy `verifier` sau mỗi task từ Task 3 (khi đã có hook ở Task 2).

**Nhánh và PR (Khánh chốt 18/12/2026, thay cho "mỗi mốc một nhánh"):** cả phase làm trên **một nhánh** `p1-gateway-core-web`, mỗi task đúng **một commit** (có thể thêm commit sửa lỗi nhỏ nếu CI đỏ), Khánh merge **một lần** cuối phase. **Hỏi Khánh trước mỗi lần push.** Các mốc A–E (Task 1–2, 3–5, 6–9, 10–14, 15) chỉ còn là điểm dừng để review, không còn là nhánh riêng.

## Tổng quan task

| # | Task | Model | Phụ thuộc |
|---|---|---|---|
| 0 | Chuẩn bị máy (Node, Playwright deps) | Khánh tự làm | – |
| 1 | Việc mang sang từ P0: DB, provision, test | Sonnet | – |
| 2 | Harness P1: hook `verifier`, hook ruff + test sau khi sửa | Sonnet | 1 |
| 3 | `hub_common.web` + `hub_common.log`: request id, RFC 9457, structlog | Sonnet | 1 |
| 4 | Khung `core`: hexagonal, health, Alembic, Docker, import-linter 4 lớp | Sonnet | 3 |
| 5 | Gateway Traefik: TLS, route, header, CORS, rate limit | Sonnet (Opus nếu fail 2 lần) | 4 |
| 6 | `hub_common.auth`: verify, JWKS, `require_scope`, token giả cho test | Sonnet | 3 |
| 7 | `core` auth 1: user, argon2, khoá ký, JWKS, login, audit | Sonnet | 5, 6 |
| 8 | `core` auth 2: refresh rotation, dùng lại, logout, logout-all, CSRF | Sonnet (Opus nếu fail 2 lần) | 7 |
| 9 | `core` auth 3: backoff theo IP, cảnh báo IP lạ, `Notifier` | Sonnet | 8 |
| 10 | Registry + manifest + service giả | Sonnet | 7 |
| 11 | Hub SPA 1: công cụ FE, đăng nhập, phiên | Sonnet | 8 |
| 12 | Hub SPA 2: menu động, module, `unavailable` | Sonnet | 10, 11 |
| 13 | Landing Astro + cảnh 3D đơn giản | Sonnet (skill `frontend-design`) | 5 |
| 14 | E2E Playwright + CI | Sonnet | 12, 13 |
| 15 | Tổng kết, review bảo mật auth (Opus), điểm dừng | Sonnet viết, Opus review | 14 |

## Cấu trúc file sau P1 (phần mới)

```
.nvmrc  package.json  package-lock.json  biome.json  .dockerignore
contracts/manifest.v1.schema.json
libs/hub_common/src/hub_common/{web/,log.py,auth/,testing/,manifest.py}
services/core/  pyproject.toml  Dockerfile  alembic.ini  migrations/
  src/core/{domain/,application/,adapters/{http,db,keys,registry,notify,cli}/,bootstrap.py,settings.py}
  tests/{unit,integration,smoke}/
web/       package.json  vite.config.ts  Dockerfile  nginx.conf  src/{hub/,modules/core/}  tests/  e2e/
landing/   package.json  astro.config.mjs  Dockerfile  nginx.conf  src/  public/  CREDITS.md
deploy/traefik/{traefik.yaml,dynamic/{routes,middlewares,tls}.yaml}
deploy/registry.yaml  deploy/registry.e2e.yaml  deploy/demo/{nginx.conf,manifest.json}
tools/hub_tools/src/hub_tools/{certs.py,pytest_no_skip.py,hooks/{verifier_guard,after_edit}.py,testing/postgres.py}
docs/adr/{002-traefik,003-own-auth,006-static-registry}.md  docs/runbooks/rotate-jwt-keys.md
docs/learn/{p1,p1-auth}.md  docs/notes/p1/
var/  (git ignore: certs/, keys/)
```

---

### Task 0: Chuẩn bị (Khánh làm bằng tay)

- [x] **Bước 1:** Sửa sổ sách P0: tick Bước 5 Task 7 trong `plan-p0.md`, sửa trạng thái "chờ merge" trong `progress.md` (PR #1 đã merge ở `3bc1738`). *(Làm trong phiên lập plan này.)*
- [x] **Bước 2:** Cài Node 26 LTS **trong WSL** (hiện `node` không có, `npm` đang trỏ sang bản Windows): cài `fnm` rồi `fnm install 26 && fnm default 26`. Kiểm tra `which node npm` đều nằm trong `~`, không phải `/mnt/c/`. *(Đã làm 18/12/2026: máy thiếu `unzip` nên script cài fnm dừng; đã tải binary fnm 1.39.0 vào `~/.local/share/fnm`, thêm vào `~/.bashrc`, Node v26.15.1, npm 11.21.3.)*
- [x] **Bước 3:** Thư viện hệ thống cho Playwright (cần sudo): `npx -y playwright@1.66.1 install-deps chromium`. *(Không cần: `make e2e` chạy được ở máy và CI cài bằng `--with-deps`.)*
- [x] **Bước 4:** Kiểm tra cổng 8080, 8443, 18080 trên Windows còn trống: `netstat -ano | findstr ":8443 :8080 :18080"` trong PowerShell. Bị chiếm thì báo Claude để đổi trong `.env.example`. *(18/12/2026: cả ba cổng trống.)*

**Tiêu chí xong:** `node --version` ra `v26.x`, `npm --version` chạy trong WSL, lệnh ở bước 3 exit 0.

---

### Task 1: Việc mang sang từ P0

**Model:** Sonnet. **Mục tiêu:** đóng các phát hiện review chưa sửa ở `progress.md` (mục Task 7) trước khi có query thật.

**Files:**
- Modify: `libs/hub_common/src/hub_common/db/{settings,engine}.py`, `deploy/compose/postgres/provision-db.sh`, `deploy/compose/compose.yaml`, `.env.example`, `pyproject.toml`
- Modify: `libs/hub_common/tests/integration/{conftest,test_db_isolation}.py`, `libs/hub_common/tests/unit/test_db_engine.py`
- Create: `libs/hub_common/tests/unit/test_provision_script.py`, `libs/hub_common/tests/integration/test_db_timeouts.py`, `tools/hub_tools/src/hub_tools/pytest_no_skip.py`, `tools/hub_tools/tests/unit/test_pytest_no_skip.py`

**Interfaces:**
- Produces: `DatabaseSettings` thêm `pool_timeout_seconds: PositiveFloat = 5.0` (env `HUB_DB_POOL_TIMEOUT_SECONDS`) và `statement_timeout_ms: PositiveInt = 5000` (env `HUB_DB_STATEMENT_TIMEOUT_MS`).
- Produces: `create_database_engine` truyền `pool_timeout=settings.pool_timeout_seconds`, `connect_args={"timeout": ..., "command_timeout": settings.statement_timeout_ms / 1000 + 1, "server_settings": {"statement_timeout": str(settings.statement_timeout_ms)}}`.
- Produces: fixture `connect_with(**overrides) -> AsyncEngine` trong `libs/hub_common/tests/integration/conftest.py`: engine của `core_svc` trên container `postgres` (scope session), `overrides` là field của `DatabaseSettings`; engine được `dispose()` khi test xong.
- Produces: pytest plugin `hub_tools.pytest_no_skip`: phiên test có test bị skip thì exit code 1 và in `skipped tests are not allowed: <nodeid>`.

- [x] **Bước 1: Viết test trước**

```python
# test_db_timeouts.py (integration, dùng fixture postgres của conftest)
async def test_query_longer_than_statement_timeout_is_cancelled(connect_with) -> None:
    engine = connect_with(statement_timeout_ms=100)
    with pytest.raises(DBAPIError, match="statement timeout"):
        async with engine.connect() as conn:
            await conn.execute(text("SELECT pg_sleep(1)"))

async def test_borrowing_from_exhausted_pool_times_out(connect_with) -> None:
    engine = connect_with(pool_size=1, max_overflow=0, pool_timeout_seconds=0.2)
    async with engine.connect():
        with pytest.raises(sqlalchemy.exc.TimeoutError):
            async with engine.connect():
                pass

# test_db_isolation.py, thêm
@pytest.mark.parametrize("database", ["postgres", "template1"])
async def test_service_role_cannot_connect_to_maintenance_databases(..., database: str) -> None:
    # connect core_svc vào `database` → asyncpg InsufficientPrivilegeError / "permission denied for database"

async def test_reprovisioning_hands_existing_schema_to_its_role(fresh_postgres, provision, ...) -> None:
    # superuser: CREATE SCHEMA studio (owner postgres) → provision với "core ... studio"
    # → SELECT nspowner::regrole::text FROM pg_namespace WHERE nspname='studio' == "studio_svc"

def test_provision_rejects_invalid_service_name_before_changing_anything(fresh_postgres, provision) -> None:
    # HUB_DB_SERVICES="newsvc bad-name" → exit != 0, stderr chứa "bad-name",
    # SELECT count(*) FROM pg_roles WHERE rolname='newsvc_svc' == 0

# sửa test_provision_fails_when_a_password_is_missing: thêm assert role của service đứng trước chưa được tạo.

# test_provision_script.py (unit, không cần Docker): chuyển test CRLF sang đây, thêm
def test_provision_script_is_executable_in_git() -> None:
    mode = subprocess.run(["git", "ls-files", "-s", str(SCRIPT)], capture_output=True, text=True,
                          check=True, timeout=10).stdout.split()[0]
    assert mode == "100755"

# test_pytest_no_skip.py (dùng fixture `pytester`)
def test_session_fails_when_a_test_is_skipped(pytester) -> None: ...   # exit 1, có "skipped tests are not allowed"
def test_session_passes_when_nothing_is_skipped(pytester) -> None: ... # exit 0
```

Mọi `subprocess.run` trong test có `timeout=`. Bỏ các assert đọc thuộc tính private (`_max_overflow`, `_pre_ping`) trong `test_db_engine.py`: thay bằng assert trên `create_async_engine` được gọi với đúng tham số qua `monkeypatch` thay `hub_common.db.engine.create_async_engine` bằng hàm ghi lại kwargs.

Chạy `make test s=hub_common`, `make test s=hub_tools`. Kỳ vọng: FAIL đúng các test mới.

- [x] **Bước 2: Code.**
  - `settings.py`, `engine.py` theo Interfaces. `# WATCH:` `statement_timeout` là phía server (Postgres huỷ query), `command_timeout` là phía client (asyncpg bỏ chờ khi mạng treo).
  - `provision-db.sh`: kiểm tên service khớp `^[a-z][a-z0-9_]{0,30}$` trong vòng lặp kiểm tra đầu tiên; thêm vào khối chạy một lần `REVOKE ALL ON DATABASE postgres FROM PUBLIC; REVOKE ALL ON DATABASE template1 FROM PUBLIC;`; sau `CREATE SCHEMA IF NOT EXISTS` thêm `ALTER SCHEMA :"svc" OWNER TO :"role";`.
  - `compose.yaml`: healthcheck thêm `start_period: 20s`.
  - `.env.example`: mẫu `HUB_DB_PORT=15432` (5432 là Postgres của Windows), thêm hai biến mới.
  - `pytest_no_skip.py`: hook `pytest_terminal_summary` đọc `terminalreporter.stats.get("skipped")`, có thì `session.exitstatus = 1`. Đăng ký trong `addopts`: thêm `-p hub_tools.pytest_no_skip`.
  - `pyproject.toml`: chưa bỏ `disable_warnings` (làm ở Task 4).

- [x] **Bước 3:** `make check`, `make up`, `make db-provision`, `make smoke`. Kỳ vọng: xanh. Thử thêm tạm `pytest.skip()` vào một test, chạy `make test s=hub_tools`: exit 1, rồi hoàn tác.

- [x] **Bước 4: Commit** `fix: add query and pool timeouts, tighten db provisioning`.

**Lệnh kiểm tra:** `make check`, `make db-provision`, `make smoke`.
**Tiêu chí xong:** các lệnh exit 0; đã thấy plugin no-skip đỏ thật; mọi mục "Review, chưa sửa" ở `progress.md` Task 7 đã được sửa hoặc ghi rõ vì sao bỏ (mục `ci.yml` đã sửa ở `954c3cb`).

---

### Task 2: Harness P1

**Model:** Sonnet. **Mục tiêu:** `verifier` không chạy được lệnh ngoài danh sách kể cả khi phiên chính ở auto mode; mỗi lần sửa file Python, Claude thấy ngay lỗi ruff và test hỏng (spec §11.7e P1).

**Files:**
- Create: `tools/hub_tools/src/hub_tools/hooks/{__init__,verifier_guard,after_edit}.py`, test tương ứng trong `tools/hub_tools/tests/unit/`
- Modify: `.claude/agents/verifier.md` (frontmatter `hooks`; thân bài thêm `make test-unit`, `make web-check` vào danh sách lệnh), `.claude/settings.json` (`hooks.PostToolUse`, deny mới), `tools/hub_tools/tests/unit/test_harness.py`, `docs/learn/harness.md`

**Interfaces:**
- Produces: `python -m hub_tools.hooks.verifier_guard`: đọc JSON hook từ stdin; `tool_input.command` khớp `ALLOWED = re.compile(r"make (lint|types|imports|test|test-unit|check|smoke|web-check)( s=[a-z_]+)?")` bằng `fullmatch` thì exit 0, ngược lại exit 2 và stderr `verifier may only run: make lint|types|imports|test|test-unit|check|smoke|web-check [s=<pkg>]`.
- Produces: `python -m hub_tools.hooks.after_edit`: đọc `tool_input.file_path`; bỏ qua file không phải `.py` hoặc ngoài repo (exit 0). Với file `.py`: chạy `ruff check --fix` + `ruff format` trên file đó, rồi `pytest -q --tb=line -x -m "not integration and not smoke" <thư mục tests/unit của package chứa file>`, mỗi lệnh `timeout=60`. Có lỗi thì exit 2, stderr tối đa **30 dòng** (lỗi, không có log thành công).
- Produces: hàm thuần `package_root(path: Path, repo: Path) -> Path | None` (thư mục `libs/<x>`, `tools/<x>`, `services/<x>` chứa file).

- [x] **Bước 1: Xác minh cú pháp** hook trong frontmatter subagent bằng tài liệu Claude Code hiện hành (agent `claude-code-guide`): tên key, matcher `Bash`, input JSON có `tool_input.command`. Ghi link vào `harness.md`. Nếu frontmatter không hỗ trợ hook thì dùng hook `PreToolUse` trong `settings.json` lọc theo field `agent_type == "verifier"`, và ghi lại.

- [x] **Bước 2: Viết test trước**

```python
@pytest.mark.parametrize("command", ["make test", "make test s=core", "make check", "make web-check"])
def test_verifier_guard_allows_listed_make_targets(command: str) -> None:
    assert run_guard({"tool_input": {"command": command}}).returncode == 0

@pytest.mark.parametrize("command", [
    "make db-reset", "make test; rm -rf x", "make test && touch x", "make test s=core | tail",
    "touch x", "make  test", "make test s=../x",
])
def test_verifier_guard_blocks_everything_else(command: str) -> None:
    result = run_guard({"tool_input": {"command": command}})
    assert result.returncode == 2
    assert "verifier may only run" in result.stderr

def test_package_root_finds_owning_package(tmp_path) -> None: ...  # services/core/src/core/x.py → services/core
def test_after_edit_ignores_non_python_files(...) -> None: ...      # exit 0, không chạy gì
def test_after_edit_reports_ruff_errors_in_at_most_30_lines(...) -> None: ...

# test_harness.py, thêm
def test_verifier_has_command_guard_hook() -> None: ...
def test_settings_run_after_edit_hook_on_python_edits() -> None: ...
def test_settings_deny_reading_generated_secrets() -> None:
    assert {"Read(./var/keys/**)", "Read(./var/certs/*.key)"} <= set(load_settings()["permissions"]["deny"])
```

`run_guard` gọi `subprocess.run([sys.executable, "-m", "hub_tools.hooks.verifier_guard"], input=json.dumps(...), timeout=10, ...)`. Kỳ vọng: FAIL vì thiếu module.

- [x] **Bước 3: Code** hai module và cấu hình. Hook command dùng `uv run --quiet python -m ...`. `PostToolUse` matcher `Edit|Write|MultiEdit`.

- [x] **Bước 4: Thử thật** bằng `claude -p` mới, chế độ auto. Ghi bảng kết quả vào `harness.md` mục P1:
  - nhờ `verifier` chạy `touch /tmp/x` → bị hook chặn (stderr của guard);
  - nhờ `verifier` chạy `make test s=hub_tools` → PASS;
  - sửa một file `.py` thêm import thừa → phiên thấy lỗi ruff đã tự sửa hoặc báo lỗi, ≤ 30 dòng.

- [x] **Bước 5: Commit** `chore: guard verifier commands and lint after edits`.

**Lệnh kiểm tra:** `make check`, các phép thử ở bước 4.
**Tiêu chí xong:** test xanh; phép thử auto mode bị chặn thật; `harness.md` có mục P1 (thành phần, vì sao, đo thời gian hook thêm vào mỗi lần sửa).

---

### Task 3: `hub_common.web` và `hub_common.log`

**Model:** Sonnet. **Mục tiêu:** mọi service có cùng request id, cùng định dạng lỗi RFC 9457 và log JSON có `request_id`.

**Files:**
- Create: `libs/hub_common/src/hub_common/web/{__init__,request_id,problems}.py`, `libs/hub_common/src/hub_common/log.py`
- Modify: `libs/hub_common/pyproject.toml` (thêm `fastapi`, `structlog`), `.importlinter` (không đổi contract)
- Test: `libs/hub_common/tests/unit/{test_request_id,test_problems,test_log}.py`

**Interfaces** (export qua `__all__`):
- `REQUEST_ID_HEADER: Final = "X-Request-Id"`; `request_id_var: ContextVar[str | None]`.
- `RequestIdMiddleware` (ASGI thuần, không `BaseHTTPMiddleware`): header vào là UUID hợp lệ thì giữ, thiếu hoặc sai thì tạo `uuid4()`; set `request_id_var` và `structlog.contextvars`; trả header ra.
- `@dataclass(frozen=True, slots=True, kw_only=True) class ProblemSpec: status: int; slug: str; title: str`.
- `install_problem_handlers(app: FastAPI, mapping: Mapping[type[Exception], ProblemSpec]) -> None`: exception có trong `mapping` (khớp theo MRO) → problem với `detail=str(exc)`; `HTTPException` → status của nó, slug `http-<status>`; `RequestValidationError` → 422, slug `validation-error`, `detail` là danh sách lỗi rút gọn (không lặp lại input); exception khác → 500, slug `internal-error`, `detail` cố định `"Unexpected error"`, log `exception` kèm stack.
- `configure_logging(*, level: str = "INFO", json: bool = True) -> None`: structlog JSON ra stdout, có `timestamp` UTC ISO, `level`, `request_id`.

- [x] **Bước 1: Viết test trước** (app FastAPI nhỏ trong test, gọi bằng `httpx.AsyncClient(transport=ASGITransport(app))`)

```python
async def test_generates_request_id_when_missing(client) -> None:
    response = await client.get("/ok")
    assert UUID(response.headers["X-Request-Id"])

async def test_keeps_valid_incoming_request_id(client) -> None:
    rid = str(uuid4())
    assert (await client.get("/ok", headers={"X-Request-Id": rid})).headers["X-Request-Id"] == rid

@pytest.mark.parametrize("bad", ["", "abc", "x" * 200, "1; DROP TABLE"])
async def test_replaces_invalid_request_id(client, bad: str) -> None: ...

async def test_mapped_exception_becomes_problem_json(client) -> None:
    response = await client.get("/boom-mapped")   # raise ThingNotFound("thing 7 not found")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body == {"type": "urn:hub:problem:thing-not-found", "title": "Thing not found", "status": 404,
                    "detail": "thing 7 not found", "instance": "/boom-mapped",
                    "request_id": response.headers["X-Request-Id"]}

async def test_unexpected_exception_hides_details(client, capsys) -> None:
    # raise RuntimeError("db password=hunter2") → 500, "hunter2" không có trong body; log có "exception" và request_id

async def test_validation_error_is_422_problem(client) -> None: ...
async def test_log_lines_carry_request_id(client, capsys) -> None: ...
```

Kỳ vọng: FAIL vì thiếu module.

- [x] **Bước 2: Code.** `# JAVA≈:` `install_problem_handlers` ≈ `@ControllerAdvice` + `ProblemDetail` của Spring 6. `# WATCH:` không dùng `BaseHTTPMiddleware` (vỡ contextvar với streaming và chậm hơn).
- [x] **Bước 3:** `make check`. Kỳ vọng: xanh.
- [x] **Bước 4: Commit** `feat(hub-common): add request id, problem details and json logging`.

**Lệnh kiểm tra:** `make test s=hub_common`, `make check`.
**Tiêu chí xong:** xanh; `learn/p1.md` có mục ASGI middleware và contextvars.

---

### Task 4: Khung service `core`

**Model:** Sonnet. **Mục tiêu:** `make up` chạy được `core` (chưa có auth), migration chạy thành job riêng, kiến trúc 4 lớp được import-linter kiểm.

**Files:**
- Create: `services/core/pyproject.toml` (dist `hub-core`, import package `core`), `services/core/src/core/{__init__,py.typed,settings,bootstrap}.py`, `services/core/src/core/{domain,application}/__init__.py`, `services/core/src/core/adapters/{__init__,http/__init__,http/health.py,db/__init__}.py`
- Create: `services/core/alembic.ini`, `services/core/migrations/{env.py,script.py.mako,versions/0001_baseline.py}`, `services/core/Dockerfile`, `.dockerignore`
- Create: `services/core/tests/unit/test_health.py`, `services/core/tests/integration/{conftest.py,test_migrations.py}`, `services/core/tests/smoke/test_core_container.py` (Task 5 mới gọi qua gateway; ở đây kiểm bằng `docker compose ps`)
- Modify: `pyproject.toml` (bỏ `disable_warnings`, thêm `hub-core` vào dev group và sources), `.importlinter`, `deploy/compose/compose.yaml`, `Makefile`, `.env.example`, `libs/hub_common/tests/integration/conftest.py` (tách fixture Postgres dùng chung sang `tools/hub_tools/src/hub_tools/testing/postgres.py`)

**Interfaces:**
- `CoreSettings(BaseSettings)`, `env_prefix="HUB_CORE_"`, `frozen=True`: `public_origin: str`, `issuer: str`, `keys_dir: Path`, `registry_file: Path`, `access_token_ttl_seconds: PositiveInt = 900`, `refresh_token_ttl_seconds: PositiveInt = 604800`, `refresh_cookie_name: str = "hub_refresh"`, `refresh_cookie_path: str = "/api/core/v1/auth"`, `manifest_timeout_seconds: PositiveFloat = 2.0`, `manifest_cache_seconds: PositiveFloat = 15.0`, `log_level: str = "INFO"`. Task này chỉ cần field có giá trị mặc định cùng `public_origin`, `issuer`; field khác thêm ở task dùng nó.
- `create_app(settings: CoreSettings | None = None, database: DatabaseSettings | None = None) -> FastAPI` trong `bootstrap.py` (uvicorn `--factory`). Lifespan tạo và `dispose()` engine.
- `GET /health/live` → 200 `{"status": "ok"}` không chạm DB. `GET /health/ready` → 200 nếu `SELECT 1` thành công trong 2 s, ngược lại 503 problem slug `not-ready`. Hai endpoint này **không** có tiền tố `/v1` và không đi qua gateway.
- `hub_tools.testing.postgres`: `start_postgres() -> DockerContainer` (image từ `compose.yaml`, chạy `provision-db.sh`), dùng lại ở test integration của `core`. Đặt ở `hub_tools` vì cần `testcontainers` (dependency dev).
- Compose: service `core-migrate` (cùng image, `command: ["alembic", "-c", "services/core/alembic.ini", "upgrade", "head"]`, `restart: "no"`), service `core` `depends_on: {postgres: service_healthy, core-migrate: service_completed_successfully}`, `mem_limit: 160m`, healthcheck gọi `/health/ready` bằng `python -c` + `urllib`, không publish cổng. Cả hai không có `profiles` (luôn chạy, như Postgres).
- Makefile: `up` nhận nhiều profile: `$(foreach p,$(profile),--profile $(p))`; `build`: `$(COMPOSE) build`.

- [x] **Bước 1: Viết test trước**

```python
async def test_liveness_does_not_touch_database(app_without_db) -> None:
    assert (await client(app_without_db).get("/health/live")).json() == {"status": "ok"}

async def test_readiness_is_503_when_database_is_down(app_with_unreachable_db) -> None:
    response = await client(app_with_unreachable_db).get("/health/ready")
    assert response.status_code == 503
    assert response.json()["type"] == "urn:hub:problem:not-ready"

# integration
async def test_migrations_upgrade_and_downgrade_cleanly(core_database) -> None:
    # alembic upgrade head → downgrade base → upgrade head, không lỗi;
    # bảng alembic_version nằm ở schema "core"
```

Kỳ vọng: FAIL.

- [x] **Bước 2: Code khung.** `migrations/env.py` async, đọc `DatabaseSettings`, `version_table_schema="core"`, `include_schemas=False`. `0001_baseline` rỗng (revision cố định `"0001"`). Dockerfile multi-stage: `ghcr.io/astral-sh/uv` copy binary, base `python:3.15.3-slim-trixie`, `uv sync --locked --no-dev --package hub-core`, user không root `app`, `CMD ["uvicorn", "core.bootstrap:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]`. `# WATCH:` `forwarded-allow-ips=*` chỉ an toàn vì `core` không publish cổng; Traefik ghi đè `X-Forwarded-For` (Task 5).
- [x] **Bước 3: import-linter.** `root_packages` thêm `core`. Contract mới:
  - `core-layers` (`type = layers`): `core.bootstrap` > `core.adapters` > `core.application` > `core.domain`.
  - `core-domain-is-pure` (`type = forbidden`, `include_external_packages = True`): `core.domain` không import `fastapi`, `starlette`, `sqlalchemy`, `httpx`, `pydantic`, `structlog`, `jwt`, `argon2`.
  - `no-test-helpers-in-production` (`forbidden`): `core`, `hub_common.web`, `hub_common.auth`, `hub_common.db` không import `hub_common.testing`, `hub_tools`.
  Thử thật: thêm tạm `import fastapi` vào `core/domain/__init__.py`, `make imports` → `BROKEN`, hoàn tác.
- [x] **Bước 4:** Bỏ `disable_warnings = ["module-not-imported"]`. `make coverage` không được in `module-not-imported`.
- [x] **Bước 5:** `make check`, `make build`, `make up`, `docker compose ... ps` thấy `core` healthy và `core-migrate` exited 0. Smoke `test_core_container.py`: chạy `docker compose exec -T core python -c ...` gọi `/health/ready` trả 200.
- [x] **Bước 6: Commit** `feat(core): add service skeleton with health, migrations and layer contracts`.

**Lệnh kiểm tra:** `make check`, `make build`, `make up`, `make smoke`.
**Tiêu chí xong:** xanh; đã thấy contract đỏ thật; `make down && make up` vẫn healthy (migration idempotent).

---

### Task 5: Gateway Traefik

**Model:** Sonnet; fail 2 lần thì chuyển Opus. **Mục tiêu:** mọi request đi qua `https://localhost:8443` với TLS tự ký, đúng bảng route §3.2.

**Files:**
- Create: `deploy/traefik/traefik.yaml`, `deploy/traefik/dynamic/{routes,middlewares,tls}.yaml`, `tools/hub_tools/src/hub_tools/certs.py`, `docs/adr/002-traefik.md`
- Modify: `deploy/compose/compose.yaml`, `Makefile`, `.env.example`, `.gitignore` (`var/`), `.github/workflows/ci.yml`
- Test: `tools/hub_tools/tests/unit/test_certs.py`, `services/core/tests/smoke/test_gateway.py`

**Interfaces:**
- `hub_tools.certs.ensure_self_signed_cert(cert: Path, key: Path, *, hosts: Sequence[str] = ("localhost", "127.0.0.1")) -> bool`: tạo cert RSA 2048, SAN đủ `hosts`, hạn 825 ngày, key `chmod 600`; file đã có thì không ghi đè, trả False. `main()`: ghi vào `var/certs/localhost.{crt,key}`.
- Make: `certs`: `uv run python -m hub_tools.certs`.
- Traefik `traefik:v3.8.3`, `mem_limit: 64m`, file provider `/etc/traefik/dynamic` (watch), **không** mount Docker socket. Entrypoint `web` :80 (redirect sang `websecure`), `websecure` :443, `traefik` :8080 (dashboard, `api.insecure: true`, chỉ bind `127.0.0.1:18080`). `ping: {}` cho healthcheck. Access log JSON, có header `X-Request-Id` (`fields.headers.names.X-Request-Id: keep`). `entryPoints.*.forwardedHeaders` **không** đặt `trustedIPs`.
- Port host: `127.0.0.1:${HUB_GATEWAY_HTTP_PORT:?}:80`, `127.0.0.1:${HUB_GATEWAY_HTTPS_PORT:?}:443`, `127.0.0.1:${HUB_GATEWAY_DASHBOARD_PORT:?}:8080`. `.env.example`: 8080, 8443, 18080; thêm `HUB_CORE_PUBLIC_ORIGIN=https://localhost:8443`, `HUB_CORE_ISSUER=https://localhost:8443/api/core`.
- Router (đều trên `websecure`, `tls: {}`):

| Router | Rule | Middleware | Service |
|---|---|---|---|
| `core-auth` | `PathPrefix(`/api/core/v1/auth`)` | `auth-ratelimit`, `strip-core`, `security-headers`, `cors` | `core` |
| `core-api` | `PathPrefix(`/api/core/v1`)` | `api-ratelimit`, `strip-core`, `security-headers`, `cors` | `core` |

  `core` = `http://core:8000`. Task 12 và 13 thêm `web` (`/hub`) và `landing` (`/`). `/api/core/.well-known/*` và `/health/*` không có router → 404.
- Middleware: `strip-core` (`stripPrefix: /api/core`), `auth-ratelimit` (`average: 30`, `period: 1m`, `burst: 10`, `sourceCriterion.ipStrategy.depth: 0`), `api-ratelimit` (`average: 50`, `period: 1s`, `burst: 100`), `security-headers` (`contentTypeNosniff`, `frameDeny`, `referrerPolicy: strict-origin-when-cross-origin`, `contentSecurityPolicy: "default-src 'none'; frame-ancestors 'none'"` cho API, **không** `stsSeconds`), `cors` (`accessControlAllowOriginList: [https://localhost:8443]`, `accessControlAllowCredentials: true`, methods `GET,POST,PUT,PATCH,DELETE`, headers `Authorization,Content-Type,X-Request-Id`, `accessControlMaxAge: 600`).
- `tls.yaml`: cert mặc định `var/certs/localhost.crt` (mount read-only), `minVersion: VersionTLS12`.

- [x] **Bước 1: Viết test trước**

```python
# test_certs.py
def test_creates_cert_with_localhost_san(tmp_path) -> None: ...    # đọc lại bằng cryptography.x509, SAN có "localhost"
def test_never_overwrites_existing_cert(tmp_path) -> None: ...
def test_private_key_is_owner_only(tmp_path) -> None:
    assert stat.S_IMODE(key.stat().st_mode) == 0o600

# test_gateway.py (smoke; httpx.AsyncClient(verify="var/certs/localhost.crt"))
async def test_core_is_reachable_through_gateway_with_tls(gateway) -> None:
    response = await gateway.get("/api/core/v1/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"  # 404 từ core, không phải Traefik

async def test_http_redirects_to_https(...) -> None: ...                     # 301/308, Location https://
@pytest.mark.parametrize("path", ["/api/core/.well-known/jwks.json", "/health/ready", "/api/core/health/ready"])
async def test_internal_endpoints_are_not_public(gateway, path) -> None:
    assert (await gateway.get(path)).status_code == 404

async def test_unknown_origin_gets_no_cors_headers(gateway) -> None:
    response = await gateway.options("/api/core/v1/auth/login", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in response.headers

async def test_hub_origin_gets_cors_headers(gateway) -> None: ...
async def test_security_headers_present_and_no_hsts(gateway) -> None:
    headers = (await gateway.get("/api/core/v1/x")).headers
    assert headers["x-content-type-options"] == "nosniff"
    assert "strict-transport-security" not in headers

async def test_auth_paths_are_rate_limited(gateway) -> None:
    statuses = [(await gateway.get("/api/core/v1/auth/probe")).status_code for _ in range(15)]
    assert 429 in statuses
    await asyncio.sleep(25)   # WATCH: trả lại bucket cho test sau (30/phút ≈ 1 token mỗi 2 s)
```

Đặt test rate limit ở file riêng `test_gateway_rate_limit.py` để thấy rõ nó tiêu bucket. IP giả trong `X-Forwarded-For` chưa quan sát được từ ngoài ở task này: ghi `# WATCH:` trong `traefik.yaml`, test nằm ở Task 9. Kỳ vọng: FAIL.

- [x] **Bước 2: Code** cấu hình và `certs.py`. `make up` phụ thuộc cert: target `up` thêm dòng đầu `uv run python -m hub_tools.certs`. CI: không đổi bước (đã có `make up`).
- [x] **Bước 3: ADR-002** Traefik so với Kong / APISIX: file provider thay docker provider (không cần Docker socket), verify JWT ở service thay forwardAuth (G2), `X-Request-Id` do service tạo vì Traefik không có middleware sẵn, chỉ có plugin cộng đồng (Khánh chốt 18/12/2026), không HSTS ở dev.
- [x] **Bước 4:** `make check`, `make up`, `make smoke`. Mở `https://localhost:8443/api/core/v1/x` từ trình duyệt Windows: cảnh báo cert, chấp nhận, thấy problem JSON 404.
- [x] **Bước 5: Commit** `feat(gateway): route core through traefik with tls and rate limits`.

**Lệnh kiểm tra:** `make check`, `make up`, `make smoke`.
**Tiêu chí xong:** xanh, kể cả CI; ADR-002 có trong `docs/adr/`.

---

### Task 6: `hub_common.auth`

**Model:** Sonnet. **Mục tiêu:** mọi service verify token offline và kiểm scope theo cùng một cách (§3.4, "Thư viện chung").

**Files:**
- Create: `libs/hub_common/src/hub_common/auth/{__init__,claims,keys,verify,dependencies,settings,errors}.py`, `libs/hub_common/src/hub_common/testing/{__init__,tokens}.py`
- Modify: `libs/hub_common/pyproject.toml` (`pyjwt[crypto]`, `httpx`)
- Test: `libs/hub_common/tests/unit/{test_verify_token,test_jwks_client,test_require_scope}.py`
- Create: `docs/learn/p1-auth.md` (mục "Verify token ở resource server")

**Interfaces** (export qua `__all__` của `hub_common.auth`):
- `ALGORITHM: Final = "RS256"`, `AUDIENCE: Final = "hub-api"`, `LEEWAY_SECONDS: Final = 10`.
- `@dataclass(frozen=True, slots=True, kw_only=True) class TokenClaims: subject: str; scopes: frozenset[str]; token_id: str; issued_at: datetime; expires_at: datetime`.
- Lỗi: `AuthError(Exception)` → `InvalidToken`, `InsufficientScope(required: str)`.
- `class KeySource(Protocol): async def get_key(self, kid: str) -> jwt.PyJWK: ...` (raise `InvalidToken` khi không có).
- `StaticKeySource(keys: Mapping[str, jwt.PyJWK])` (core dùng, không gọi HTTP tới chính nó).
- `JWKSClient(http: httpx.AsyncClient, url: str, *, ttl_seconds: float = 300, min_refresh_interval_seconds: float = 30, timeout_seconds: float = 2, clock: Callable[[], float] = time.monotonic)`, implement `KeySource`. Lần đầu và khi quá TTL thì tải lại; gặp `kid` lạ thì tải lại **tối đa một lần mỗi 30 s**; tải lỗi mà đang có cache thì giữ cache cũ và log `jwks_refresh_failed`; refresh đồng thời dùng chung một `asyncio.Lock`. Chỉ nhận key `kty == "RSA"`.
- `async def verify_token(token: str, *, keys: KeySource, issuer: str, audience: str = AUDIENCE) -> TokenClaims`: đọc header chưa verify, bắt buộc `alg == "RS256"` và có `kid`; `jwt.decode(..., algorithms=[ALGORITHM], audience=audience, issuer=issuer, leeway=LEEWAY_SECONDS, options={"require": ["exp", "iat", "iss", "aud", "sub", "jti", "scope"]})`; `scope` là chuỗi cách nhau bởi dấu cách. Mọi lỗi của PyJWT → `InvalidToken` (`raise ... from err`).
- `AuthSettings(BaseSettings)`, `env_prefix="HUB_AUTH_"`: `jwks_url: str`, `issuer: str`.
- `def require_scope(scope: str) -> Callable[..., Awaitable[TokenClaims]]`: dependency FastAPI; lấy `KeySource` và issuer từ `request.app.state.auth` (`AuthState(keys: KeySource, issuer: str)`); thiếu/sai `Authorization: Bearer` → 401 kèm `WWW-Authenticate: Bearer error="invalid_token"`; thiếu scope → 403 `WWW-Authenticate: Bearer error="insufficient_scope", scope="<scope>"`. Trả về problem RFC 9457 (slug `invalid-token`, `insufficient-scope`). `def current_claims() -> ...`: như trên nhưng không đòi scope.
- `hub_common.testing.tokens.TokenFactory(issuer: str = "https://test/api/core")`: `issue(*, subject="user-1", scopes=("hub:read",), ttl=timedelta(minutes=15), **overrides) -> str`, `rotate() -> None` (thêm key mới, giữ key cũ), `jwks() -> dict`, `key_source() -> StaticKeySource`, `sign_raw(header: dict, payload: dict, key=...) -> str` để dựng token độc.
- `# JAVA≈:` `require_scope` ≈ `@PreAuthorize("hasAuthority('SCOPE_x')")`; `JWKSClient` ≈ `NimbusJwtDecoder.withJwkSetUri`.

- [x] **Bước 1: Viết test trước** (spec §3.4 "Test bắt buộc P1", phần resource server)

```python
async def test_accepts_valid_token(factory) -> None:
    claims = await verify_token(factory.issue(scopes=("hub:read",)), keys=factory.key_source(), issuer=ISS)
    assert claims.scopes == frozenset({"hub:read"})

@pytest.mark.parametrize("case", ["expired_beyond_leeway", "wrong_signature", "wrong_aud", "wrong_iss",
                                  "missing_jti", "missing_kid", "unknown_kid", "alg_none", "hs256_with_public_key"])
async def test_rejects_bad_token(factory, case) -> None:
    with pytest.raises(InvalidToken):
        await verify_token(make_bad_token(factory, case), keys=factory.key_source(), issuer=ISS)

async def test_tokens_from_old_and_new_key_both_verify_after_rotation(factory) -> None: ...

# JWKSClient (respx giả HTTP)
async def test_unknown_kid_triggers_one_refresh(...) -> None: ...
async def test_unknown_kid_refresh_is_rate_limited(...) -> None:   # 20 kid lạ trong 1 s → đúng 1 request HTTP
async def test_keeps_stale_keys_when_jwks_endpoint_is_down(...) -> None:
    # tải lần đầu OK → endpoint trả 503 → clock vượt TTL → token vẫn verify được, log jwks_refresh_failed
async def test_concurrent_refreshes_share_one_request(...) -> None:
async def test_ignores_non_rsa_keys(...) -> None:

# require_scope
async def test_missing_bearer_is_401_with_www_authenticate(...) -> None: ...
async def test_missing_scope_is_403(...) -> None:
    assert response.status_code == 403
    assert response.json()["type"] == "urn:hub:problem:insufficient-scope"
async def test_matching_scope_passes_claims_to_handler(...) -> None: ...
```

Kỳ vọng: FAIL. Thêm `respx` vào dev group (hỏi Khánh trước `uv add`, vì nằm trong `ask`).

- [x] **Bước 2: Code.** `# WATCH:` không bao giờ lấy `alg` từ header để chọn thuật toán; danh sách `algorithms` cố định (chặn alg confusion). `# LEARN:` stale-if-error giữ G2.
- [x] **Bước 3:** `make check`. Viết mục `p1-auth.md`: sơ đồ verify, bảng "lỗi bảo mật → test chặn".
- [x] **Bước 4: Commit** `feat(hub-common): verify jwt offline with cached jwks and scopes`.

**Lệnh kiểm tra:** `make test s=hub_common`, `make check`.
**Tiêu chí xong:** xanh; mỗi case trong `test_rejects_bad_token` đã thấy đỏ trước khi code.

---

### Task 7: `core` auth 1: user, khoá ký, login

**Model:** Sonnet. **Mục tiêu:** đăng nhập được qua gateway, nhận access token và cookie refresh; JWKS nội bộ chạy.

**Files:**
- Create: `services/core/src/core/domain/{users,errors}.py`, `services/core/src/core/application/{ports,login}.py`, `services/core/src/core/adapters/db/{tables,users,refresh_tokens,audit}.py`, `services/core/src/core/adapters/keys/keyring.py`, `services/core/src/core/adapters/http/{auth,wellknown,me,deps}.py`, `services/core/src/core/adapters/cli.py`, `services/core/migrations/versions/0002_auth.py`, `docs/runbooks/rotate-jwt-keys.md`, `docs/adr/003-own-auth.md`
- Modify: `bootstrap.py`, `settings.py`, compose (`core` mount `../../var/keys/core:/keys:ro`, env), `Makefile`, `.env.example`
- Test: `services/core/tests/unit/{test_login,test_keyring}.py`, `services/core/tests/integration/{test_auth_api,test_user_repository}.py`, `services/core/tests/smoke/test_login_through_gateway.py`

**Interfaces:**
- Bảng (schema `core`, migration `0002`):
  - `users(id uuid pk, username text unique not null, password_hash text not null, scopes text[] not null, token_version int not null default 0, created_at timestamptz not null)`
  - `refresh_tokens(id uuid pk, family_id uuid not null, user_id uuid fk, token_hash bytea unique not null, token_version int not null, expires_at timestamptz not null, created_at timestamptz not null, used_at timestamptz null, revoked_at timestamptz null)`, index `(family_id)`.
  - `audit_log(id bigserial pk, occurred_at timestamptz not null, action text not null, actor text null, ip inet null, request_id text null, details jsonb not null default '{}')`.
- Domain: `User` (frozen dataclass: `id: UUID`, `username: str`, `password_hash: str`, `scopes: frozenset[str]`, `token_version: int`); `CoreError` → `InvalidCredentials`, `LoginBlocked(retry_after: int)` (dùng ở Task 9), `RefreshRejected`, `RefreshReused` (Task 8).
- Ports (`application/ports.py`, `Protocol`): `UserRepository.get_by_username(username) -> User | None`, `.get(user_id) -> User | None`; `RefreshTokenRepository.add(...)`; `AuditLog.record(action: str, *, actor: str | None, ip: str | None, details: Mapping[str, object] = {})`; `PasswordVerifier.verify(hash: str, password: str) -> bool` và `.needs_rehash(hash) -> bool` và `.hash(password) -> str`; `AccessTokenIssuer.issue(user: User) -> IssuedAccessToken(token: str, expires_in: int)`; `Clock = Callable[[], datetime]`.
- Use case `Login(users, refresh_tokens, audit, passwords, issuer, clock, settings)`; `async __call__(username: str, password: str, *, ip: str) -> LoginResult(access: IssuedAccessToken, refresh_token: str)`. User không tồn tại thì vẫn `passwords.verify(DUMMY_HASH, password)`. Thành công: tạo family mới, refresh token = `secrets.token_urlsafe(32)`, lưu `sha256` của nó; audit `login_succeeded`. Thất bại: audit `login_failed` (actor = username đã gửi), raise `InvalidCredentials`. `needs_rehash` thì cập nhật hash.
- Keyring (`adapters/keys/keyring.py`): file `<kid>.pem` trong `keys_dir`, `kid` = UTC `YYYYMMDDTHHMMSSZ`. `load_keyring(dir) -> Keyring(signing_kid: str, private_keys: dict[str, RSAPrivateKey])`; khoá ký = `kid` lớn nhất; thư mục rỗng → lỗi khởi động rõ ràng. `public_jwks(keyring) -> dict`. `rotate(dir, *, keep: int = 2, now) -> str`: tạo key RSA 2048 mới, xoá key cũ hơn `keep` key mới nhất.
- CLI `python -m core.adapters.cli`: `create-user --username U [--scope S ...]` (mật khẩu đọc bằng `getpass`, hoặc từ stdin khi có `--password-stdin`; user đã có thì cập nhật mật khẩu và scope), `rotate-keys --dir D`, `ensure-keys --dir D` (tạo key đầu tiên nếu rỗng).
- CLI `create-user` còn nhận `--username-env NAME` và `--password-env NAME` (đọc từ biến môi trường tên đó), vì recipe make không được dùng pipe.
- Make: `dev-keys`: `uv run python -m core.adapters.cli ensure-keys --dir var/keys/core`; `rotate-keys`: dòng 1 `uv run python -m core.adapters.cli rotate-keys --dir var/keys/core`, dòng 2 `$(COMPOSE) restart core`; `seed-dev-user`: `$(COMPOSE) exec -T core python -m core.adapters.cli create-user --username-env HUB_DEV_USERNAME --password-env HUB_DEV_PASSWORD --scope hub:read`. `up` thêm dòng `uv run python -m core.adapters.cli ensure-keys --dir var/keys/core` sau dòng `certs`, trước `docker compose up`.
- `.env.example`: `HUB_DEV_USERNAME=khanh`, `HUB_DEV_PASSWORD=dev-password-change-me`, `HUB_CORE_KEYS_DIR=/keys`. Compose truyền `HUB_DEV_USERNAME`, `HUB_DEV_PASSWORD` vào `core` (chỉ ở dev; bỏ ở P6).
- HTTP (sau strip prefix):
  - `POST /v1/auth/login` body `{"username": str, "password": str}` (Pydantic, `max_length` 128/1024) → 200 `{"access_token", "token_type": "Bearer", "expires_in": 900}` + `Set-Cookie` refresh theo Global Constraints, `Max-Age=604800`. Sai → 401 slug `invalid-credentials`, `detail` cố định `"Invalid username or password"`. Header `Cache-Control: no-store`.
  - `GET /v1/me` (`require_scope("hub:read")`) → `{"sub", "username", "scopes"}`.
  - `GET /.well-known/jwks.json`, `GET /.well-known/openid-configuration` (`issuer`, `jwks_uri` nội bộ `http://core:8000/.well-known/jwks.json`, `token_endpoint`, `id_token_signing_alg_values_supported: ["RS256"]`).
  - Core tự verify token bằng `StaticKeySource` lấy từ keyring (không gọi HTTP).
  - IP client: `request.client.host` (uvicorn đã xử lý `X-Forwarded-For` của Traefik).
- Mapping lỗi: `InvalidCredentials` → 401 `invalid-credentials`.
- Argon2: `argon2.PasswordHasher()` mặc định (argon2id); chạy trong `asyncio.to_thread` (blocking).

- [x] **Bước 1: Viết test trước**

```python
# unit, fake repository trong tests/
async def test_login_issues_tokens_for_valid_password(login, user) -> None: ...
async def test_unknown_user_and_wrong_password_raise_the_same_error(login, passwords_spy) -> None:
    for username, password in [("nobody", "x"), ("khanh", "wrong")]:
        with pytest.raises(InvalidCredentials) as err:
            await login(username, password, ip="10.0.0.1")
        assert str(err.value) == "Invalid username or password"
    assert passwords_spy.verify_calls == 2          # cả hai nhánh đều chạy argon2
async def test_every_login_attempt_is_audited(login, audit) -> None: ...
async def test_refresh_token_is_stored_only_as_hash(login, refresh_tokens) -> None: ...
async def test_outdated_hash_is_upgraded_on_login(...) -> None: ...

def test_newest_key_signs_and_all_keys_are_published(tmp_path) -> None: ...
def test_rotate_keeps_two_newest_keys(tmp_path) -> None: ...
def test_empty_key_directory_fails_fast(tmp_path) -> None: ...

# integration (Postgres thật + httpx ASGITransport)
async def test_login_sets_strict_httponly_refresh_cookie(api) -> None:
    cookie = response.headers["set-cookie"]
    for part in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/api/core/v1/auth", "Max-Age=604800"):
        assert part in cookie
async def test_access_token_verifies_with_published_jwks(api) -> None:
    # verify_token với JWKS lấy từ /.well-known/jwks.json; claims có aud "hub-api", iss đúng, exp-iat == 900
async def test_me_requires_hub_read_scope(api) -> None: ...
async def test_login_body_too_long_is_422(api) -> None: ...
async def test_create_user_cli_is_idempotent(...) -> None: ...

# smoke
async def test_dev_user_logs_in_through_gateway(gateway) -> None: ...
```

Kỳ vọng: FAIL.

- [x] **Bước 2: Code** theo Interfaces. `bootstrap.py` là nơi duy nhất tạo repository, hasher, keyring. `# JAVA≈:` use case ≈ `@Service`, repository SQLAlchemy ≈ `@Repository`.
- [x] **Bước 3: ADR-003** (tự dựng auth OIDC so với Keycloak; verify offline thay forwardAuth; PyJWT thay joserfc, Khánh chốt 18/12/2026). Runbook `rotate-jwt-keys.md`: `make rotate-keys`, chờ ≥ 15 phút + 5 phút TTL JWKS trước khi xoay lần nữa, cách kiểm bằng JWKS.
- [x] **Bước 4:** `make check`, `make up`, `make seed-dev-user`, `make smoke`. Ghi vào `p1-auth.md`: luồng login, argon2id, vì sao refresh token chỉ cần SHA-256 (chuỗi ngẫu nhiên 256 bit, không phải mật khẩu).
- [x] **Bước 5: Commit** `feat(core): log in with argon2 and issue rs256 access tokens`.

**Lệnh kiểm tra:** `make check`, `make up`, `make seed-dev-user`, `make smoke`.
**Tiêu chí xong:** xanh; deny `Read(./var/keys/**)` (Task 2) vẫn chặn đọc key.

---

### Task 8: `core` auth 2: refresh, logout, logout-all, CSRF

**Model:** Sonnet; fail 2 lần thì chuyển Opus. **Mục tiêu:** đủ vòng đời phiên theo §3.4 và chặn tấn công dùng lại refresh token.

**Files:**
- Create: `services/core/src/core/application/{refresh,logout}.py`, `services/core/src/core/adapters/http/csrf.py`
- Modify: `adapters/db/refresh_tokens.py`, `adapters/db/users.py`, `adapters/http/auth.py`, `bootstrap.py`
- Test: `services/core/tests/unit/test_refresh.py`, `services/core/tests/integration/{test_refresh_api,test_refresh_concurrency}.py`

**Interfaces:**
- `RefreshTokenRepository` thêm:
  - `consume(token_hash: bytes, *, now: datetime) -> RefreshRecord | None`: **một câu** `UPDATE refresh_tokens SET used_at = :now WHERE token_hash = :h AND used_at IS NULL AND revoked_at IS NULL AND expires_at > :now RETURNING ...`.
  - `find(token_hash) -> RefreshRecord | None`, `revoke_family(family_id, *, now)`, `revoke_all_for_user(user_id, *, now)`.
- `UserRepository.bump_token_version(user_id) -> int`.
- `Notifier` (Protocol, `application/ports.py`): `async notify(event: str, *, severity: Literal["info", "warning", "critical"], details: Mapping[str, object]) -> None`. Adapter `LogNotifier` (`adapters/notify/log.py`) ghi structlog `notification`. Telegram ở P3.
- Use case `RefreshSession(...)`: `async __call__(refresh_token: str, *, ip: str) -> LoginResult`:
  1. `consume` trả bản ghi → kiểm `record.token_version == user.token_version`, sai thì `revoke_family` + raise `RefreshRejected`; đúng thì phát token mới **cùng family**, hạn mới `now + 7 ngày`.
  2. `consume` trả None, `find` thấy bản ghi đã `used_at` → **dùng lại**: `revoke_family`, audit `refresh_reused`, `notifier.notify("refresh_token_reused", severity="critical", ...)`, raise `RefreshReused`.
  3. Còn lại (không có, hết hạn, đã revoke) → `RefreshRejected`.
- `Logout(refresh_token | None)`: có và tìm được thì `revoke_family`; luôn thành công. `LogoutAll(user_id)`: `bump_token_version` + `revoke_all_for_user`, audit `logout_all`.
- HTTP:
  - `POST /v1/auth/refresh` (cookie) → như login. `RefreshRejected`, `RefreshReused` → 401 slug `invalid-refresh-token` (cùng body, không tiết lộ là bị dùng lại), xoá cookie.
  - `POST /v1/auth/logout` (cookie) → 204, xoá cookie (`Max-Age=0`, cùng `Path`).
  - `POST /v1/auth/logout-all` (Bearer, `current_claims`) → 204, xoá cookie.
- CSRF (`csrf.py`): dependency `require_allowed_origin` cho `login`, `refresh`, `logout`: header `Origin` phải bằng `settings.public_origin`; thiếu hoặc khác → 403 slug `origin-not-allowed`.

- [x] **Bước 1: Viết test trước**

```python
async def test_refresh_rotates_token_and_old_one_stops_working(api) -> None: ...
async def test_reusing_rotated_token_revokes_whole_family(api, notifier) -> None:
    first = await login(); second = await refresh(first)
    assert (await refresh(first)).status_code == 401            # dùng lại
    assert (await refresh(second)).status_code == 401           # token mới nhất cũng chết
    assert notifier.events == [("refresh_token_reused", "critical")]
async def test_reuse_response_is_indistinguishable_from_invalid_token(api) -> None: ...
async def test_logout_all_rejects_every_existing_refresh_token(api) -> None: ...   # 2 phiên, logout-all, cả 2 → 401
async def test_access_token_still_works_after_logout_all_until_it_expires(api) -> None: ...  # §3.4: trễ ≤ 15 phút
async def test_logout_clears_cookie_with_same_path(api) -> None: ...
async def test_expired_refresh_token_is_rejected(api, clock) -> None: ...
@pytest.mark.parametrize("origin", [None, "https://evil.example", "https://localhost:8443.evil.example"])
async def test_cookie_endpoints_reject_foreign_origin(api, origin) -> None:   # login, refresh, logout → 403

# test_refresh_concurrency.py: Postgres thật; lặp 5 lần để bắt race
@pytest.mark.parametrize("attempt", range(5))
async def test_concurrent_refresh_with_same_token_has_exactly_one_winner(api, attempt: int) -> None:
    results = await asyncio.gather(refresh(token), refresh(token))
    assert sorted(r.status_code for r in results) == [200, 401]
```

Kỳ vọng: FAIL.

- [x] **Bước 2: Code.** `# WATCH:` không tách thành SELECT rồi UPDATE (race: hai request cùng thấy token chưa dùng). `# LEARN:` request thua ở test đồng thời bị coi là dùng lại và huỷ cả chuỗi; FE tránh bằng Web Locks (Task 11), xem Review Focus #1.
- [x] **Bước 3:** `make check`, `make up`, `make smoke`. Cập nhật `p1-auth.md`: sơ đồ refresh rotation, reuse detection, logout-all.
- [x] **Bước 4: Commit** `feat(core): rotate refresh tokens and detect reuse`.

**Lệnh kiểm tra:** `make test s=core`, `make check`.
**Tiêu chí xong:** xanh; chạy `make test s=core` 3 lần liên tiếp, test đồng thời không lần nào đỏ.

---

### Task 9: `core` auth 3: backoff theo IP, cảnh báo IP lạ

**Model:** Sonnet. **Mục tiêu:** đoán mật khẩu bị làm chậm theo IP, không khoá tài khoản (§3.4 "Bảo vệ đăng nhập").

**Files:**
- Create: `services/core/src/core/domain/backoff.py`, `services/core/src/core/adapters/db/login_attempts.py`, `services/core/migrations/versions/0003_login_attempts.py`
- Modify: `application/login.py`, `adapters/http/auth.py`
- Test: `services/core/tests/unit/{test_backoff,test_login_backoff}.py`, `services/core/tests/integration/test_login_attempts.py`, `services/core/tests/smoke/test_backoff_through_gateway.py`

**Interfaces:**
- Domain (thuần, không I/O): `FAILURES_BEFORE_BACKOFF: Final = 3`, `BASE_DELAY = timedelta(seconds=1)`, `MAX_DELAY = timedelta(minutes=15)`, `FAILURE_MEMORY = timedelta(hours=24)`. `def block_duration(consecutive_failures: int) -> timedelta`: `< 3` → 0; `n ≥ 3` → `min(BASE_DELAY * 2 ** (n - 3), MAX_DELAY)`.
- Bảng `login_attempts(ip inet pk, consecutive_failures int not null, last_failure_at timestamptz not null, blocked_until timestamptz null)`.
- Port `LoginAttempts`: `get(ip) -> AttemptState | None`, `record_failure(ip, *, now, blocked_until)`, `clear(ip)`. Ghi bằng `INSERT ... ON CONFLICT (ip) DO UPDATE` (atomic).
- `Login` thêm bước đầu: `blocked_until > now` → audit `login_blocked`, raise `LoginBlocked(retry_after=ceil(giây còn lại))` **trước** khi chạy argon2. Thất bại: lần thất bại trước cũ hơn 24 h thì đếm lại từ 1. Thành công: `clear(ip)`; nếu IP không có trong 20 lần `login_succeeded` gần nhất của user → `notifier.notify("login_from_new_ip", severity="warning", ...)`.
- HTTP: `LoginBlocked` → 429 slug `login-backoff`, header `Retry-After: <retry_after>`.

- [x] **Bước 1: Viết test trước**

```python
@pytest.mark.parametrize(("failures", "seconds"), [(0, 0), (2, 0), (3, 1), (4, 2), (5, 4), (13, 900), (50, 900)])
def test_block_duration_doubles_and_caps(failures: int, seconds: int) -> None:
    assert block_duration(failures) == timedelta(seconds=seconds)

async def test_third_failure_blocks_ip_without_locking_account(login, clock) -> None:
    # 3 lần sai từ 10.0.0.1 → lần 4 raise LoginBlocked(retry_after=1);
    # cùng lúc đó đúng mật khẩu từ 10.0.0.2 vẫn đăng nhập được
async def test_blocked_attempt_skips_password_check(login, passwords_spy) -> None: ...
async def test_success_clears_failures(...) -> None: ...
async def test_failures_older_than_24h_are_forgotten(...) -> None: ...
async def test_login_from_new_ip_notifies(...) -> None: ...
async def test_blocked_login_is_429_with_retry_after(api) -> None: ...
async def test_concurrent_failures_are_all_counted(api) -> None:   # 5 request đồng thời → consecutive_failures == 5

# smoke (qua gateway)
async def test_spoofed_forwarded_for_does_not_escape_backoff(gateway) -> None:
    statuses = []
    for i in range(4):
        r = await gateway.post("/api/core/v1/auth/login", json=BAD, headers={
            "Origin": ORIGIN, "X-Forwarded-For": f"203.0.113.{i}"})
        statuses.append((r.status_code, r.headers.get("content-type")))
    assert statuses[-1] == (429, "application/problem+json")    # 429 của core (login-backoff), không phải Traefik
    await asyncio.sleep(2)   # hết block 1 s, rồi đăng nhập đúng để xoá trạng thái cho test sau
```

Kỳ vọng: FAIL.

- [x] **Bước 2: Code.** `# WATCH:` trên Docker Desktop mọi request từ máy host tới gateway có thể mang cùng một IP (IP gateway của Docker), nên backoff ở dev gộp mọi client; ghi vào notes.
- [x] **Bước 3:** `make check`, `make up`, `make smoke`. Cập nhật `p1-auth.md`: backoff, vì sao không khoá tài khoản, bảng tổng hợp "test bắt buộc P1 §3.4 → tên test" (đủ 8 mục).
- [x] **Bước 4: Commit** `feat(core): back off repeated login failures per ip`.

**Lệnh kiểm tra:** `make check`, `make smoke`.
**Tiêu chí xong:** xanh; bảng 8 mục trong `p1-auth.md` mục nào cũng trỏ được tới test đang xanh.

---

### Task 10: Registry, manifest, service giả

**Model:** Sonnet. **Mục tiêu:** `GET /api/core/v1/registry` trả menu dựng từ `deploy/registry.yaml` và manifest của từng service; service chết thì `unavailable`.

**Files:**
- Create: `libs/hub_common/src/hub_common/manifest.py`, `contracts/manifest.v1.schema.json`, `deploy/registry.yaml`, `deploy/registry.e2e.yaml`, `deploy/demo/{nginx.conf,manifest.json}`, `docs/adr/006-static-registry.md`
- Create: `services/core/src/core/application/registry.py`, `services/core/src/core/adapters/registry/{file,manifests}.py`, `services/core/src/core/adapters/http/{registry,manifest}.py`
- Modify: `bootstrap.py` (một `httpx.AsyncClient` theo lifespan), compose, `Makefile`
- Test: `libs/hub_common/tests/unit/test_manifest_contract.py`, `services/core/tests/unit/test_registry.py`, `services/core/tests/integration/test_registry_api.py`, `services/core/tests/smoke/test_registry_through_gateway.py`

**Interfaces:**
- `hub_common.manifest` (Pydantic, `frozen`): `MenuItem(label: str, path: str)` (`path` bắt đầu bằng `/hub/`), `ServiceManifest(name: str, version: str, menu: list[MenuItem])`. `contracts/manifest.v1.schema.json` = `ServiceManifest.model_json_schema()`; test so khớp, lệch thì in lệnh sinh lại `uv run python -m hub_common.manifest > contracts/manifest.v1.schema.json`.
- `registry.yaml`: `services: [{name, url, title, icon, order}]`. P1: `core` (`http://core:8000`, title `Tổng quan`, icon `dashboard`, order 0). `registry.e2e.yaml` thêm `demo` (`http://demo:8000`, title `Demo`, icon `flask`, order 90).
- Domain: `ServiceStatus = StrEnum("available", "unavailable")`; `RegistryEntry` (frozen dataclass: `name`, `title`, `icon`, `order`, `status`, `menu: tuple[MenuLink, ...]`).
- Port `ManifestFetcher.fetch(url: str) -> ServiceManifest | None` (None khi timeout, lỗi kết nối, status ≠ 200, JSON sai schema, body > 64 KiB). Adapter `HttpManifestFetcher(client, timeout_seconds=2.0)` dùng `asyncio.timeout`.
- Use case `GetRegistry(entries, fetcher, *, cache_seconds=15.0, clock=time.monotonic)`: gọi manifest **song song** bằng `asyncio.TaskGroup`; cache **từng service** (cả kết quả `unavailable`) 15 s; sắp theo `order`; service `unavailable` có `menu=()`.
- HTTP: `GET /v1/registry` (`require_scope("hub:read")`) → `{"services": [{"name","title","icon","order","status","menu":[{"label","path"}]}]}`. `GET /manifest` (không `/v1`, nội bộ) của core: `{"name":"core","version":<version package>,"menu":[{"label":"Tổng quan","path":"/hub/core"}]}`.
- `HUB_CORE_REGISTRY_FILE`: compose truyền `/registry/${HUB_REGISTRY_FILE:-registry.yaml}`, mount `../registry*.yaml` read-only vào `/registry/`.
- Service giả `demo`: `nginx:1.31-alpine`, `profiles: ["e2e"]`, `mem_limit: 32m`, `location = /manifest` trả `deploy/demo/manifest.json`. Make: `e2e-up` với biến target-specific `e2e-up: export HUB_REGISTRY_FILE := registry.e2e.yaml`, recipe `$(COMPOSE) --profile web --profile e2e up -d --wait`.

- [x] **Bước 1: Viết test trước**

```python
def test_contract_file_matches_model() -> None: ...
async def test_unreachable_service_is_unavailable_within_timeout(fetcher_that_hangs) -> None:
    started = time.monotonic(); registry = await get_registry()
    assert registry["demo"].status == "unavailable" and time.monotonic() - started < 2.5
@pytest.mark.parametrize("bad", ["not json", '{"name": 1}', "x" * 70_000, "500"])
async def test_malformed_manifest_marks_service_unavailable(bad) -> None: ...
async def test_results_are_cached_for_15_seconds(clock) -> None:   # 14.9 s: không gọi lại; 15.1 s: gọi lại
async def test_services_are_fetched_concurrently(...) -> None:     # 3 service treo 1 s → tổng < 1.5 s
async def test_registry_requires_hub_read(api) -> None: ...
# smoke
async def test_registry_lists_core_as_available(gateway, token) -> None: ...
```

Kỳ vọng: FAIL.

- [x] **Bước 2: Code.** `# LEARN:` cache cả kết quả `unavailable` để service chết không làm mỗi request chờ 2 s.
- [x] **Bước 3: ADR-006** registry tĩnh (lý do ở §3.3) + cache 15 s / SPA 10 s (Khánh chốt 18/12/2026).
- [x] **Bước 4:** `make check`, `make up`, `make smoke`; `make e2e-up` rồi gọi registry thấy `demo` `available`; `docker compose stop demo`, ≤ 15 s sau thấy `unavailable`.
- [x] **Bước 5: Commit** `feat(core): serve service registry with cached manifests`.

**Lệnh kiểm tra:** `make check`, `make smoke`, phép thử ở bước 4.
**Tiêu chí xong:** xanh; phép thử ở bước 4 ghi thời gian thật vào `progress.md`.

---

### Task 11: Hub SPA 1: công cụ FE, đăng nhập, phiên

**Model:** Sonnet. **Mục tiêu:** SPA ở `/hub/` đăng nhập, giữ access token trong bộ nhớ, tự refresh, logout; `make check` gồm cả FE.

**Files:**
- Create: `.nvmrc` (`26`), `package.json` (npm workspaces `web`, `landing`; devDeps `@biomejs/biome`, `typescript@6.0.3`), `biome.json`
- Create: `web/{package.json,tsconfig.json,vite.config.ts,index.html,Dockerfile,nginx.conf}`, `web/src/{main.tsx,router.tsx}`, `web/src/hub/auth/{session.ts,api.ts}`, `web/src/hub/shell/{LoginPage.tsx,ShellLayout.tsx}`, `web/tests/{setup.ts,session.test.ts,LoginPage.test.tsx}`
- Modify: `Makefile`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, compose (service `web`, `profiles: ["web"]`), `deploy/traefik/dynamic/{routes,middlewares}.yaml`, `CLAUDE.md` (bảng lệnh: `web-*`; giữ ≤ 80 dòng), `.claude/settings.json` (allow `Bash(make web-check *)`, `Bash(make e2e *)`, `Bash(npm run *)`; ask `Bash(npm install *)`)

**Interfaces:**
- `web/src/hub/auth/session.ts`:
  - `getAccessToken(): string | null` (biến module, không `localStorage`/`sessionStorage`).
  - `login(username: string, password: string): Promise<void>`; `logout(): Promise<void>`; `logoutAll(): Promise<void>`.
  - `refresh(): Promise<boolean>`: single-flight trong tab (dùng chung một Promise) **và** giữa các tab (`navigator.locks.request("hub-refresh", ...)`; trong lock, nếu tab khác vừa refresh xong — nhận qua `BroadcastChannel("hub-session")` — thì dùng token đó, không gọi API).
  - `restoreSession(): Promise<boolean>`: lúc khởi động gọi `refresh()`.
- `web/src/hub/auth/api.ts`: `apiFetch(path: string, init?: RequestInit): Promise<Response>`: thêm `Authorization: Bearer`, `credentials: "same-origin"`; gặp 401 thì `refresh()` một lần rồi thử lại; refresh thất bại thì chuyển `/hub/login`. Lỗi problem+json → `throw new ProblemError(body)`.
- Router (TanStack Router, code-based): `/hub/login`, layout `/hub` (đòi phiên), con `/hub/core` (Task 12). `basepath: "/hub"`; Vite `base: "/hub/"`.
- Dockerfile: build bằng `node:26.15.1-alpine`, chạy bằng `nginx:1.31-alpine` (`try_files $uri /hub/index.html`), `mem_limit: 32m`.
- Traefik router `web`: `PathPrefix(`/hub`)` → `http://web:80`, middleware `security-headers-web` (CSP `default-src 'self'; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'`).
- Make: `web-check` gồm 3 dòng `npm run lint --workspaces --if-present`, `npm run typecheck --workspaces --if-present`, `npm run test:coverage --workspaces --if-present`; `check` thêm `web-check`. `web-dev`: `npm run dev -w web` (proxy `/api` → `https://localhost:8443`, `secure: false`).
- Vitest coverage v8, `thresholds: { lines: 70, branches: 70, functions: 70, statements: 70 }`.
- CI: thêm `actions/setup-node@v6` (`node-version-file: .nvmrc`, cache npm) và `npm ci` trước `make check`; `timeout-minutes: 25`.

- [x] **Bước 1: Viết test trước** (Vitest + Testing Library + msw)

```ts
test("access token is kept only in memory", async () => {
  await login("khanh", "pw");
  expect(getAccessToken()).toBe("tok-1");
  expect(localStorage.length).toBe(0);
  expect(sessionStorage.length).toBe(0);
});
test("two concurrent 401s trigger a single refresh", async () => {
  const calls = countRequests("/api/core/v1/auth/refresh");
  await Promise.all([apiFetch("/api/core/v1/me"), apiFetch("/api/core/v1/me")]);
  expect(calls()).toBe(1);
});
test("refresh waits for the cross-tab lock", async () => { /* navigator.locks giả: refresh chỉ chạy trong callback */ });
test("failed refresh sends the user to login", async () => { ... });
test("login page shows the problem detail on 401", async () => { ... });   // "Invalid username or password"
test("login page shows retry time on 429", async () => { ... });           // đọc Retry-After
```

`make web-check`. Kỳ vọng: FAIL.

- [x] **Bước 2: Code.** `# LEARN:` (comment TS dùng `// LEARN:`) vì sao không để token ở `localStorage` (XSS đọc được). `// WATCH:` Web Locks chỉ có trong secure context (HTTPS hoặc localhost).
- [x] **Bước 3:** `make check`, `make build`, `make up profile=web`, mở `https://localhost:8443/hub/`, đăng nhập bằng user dev, reload trang vẫn còn phiên, logout quay về login.
- [x] **Bước 4: Commit** `feat(web): add hub shell with in-memory session and refresh`.

**Lệnh kiểm tra:** `make web-check`, `make check`, phép thử ở bước 3.
**Tiêu chí xong:** xanh, kể cả CI; coverage FE ≥ 70%.

---

### Task 12: Hub SPA 2: menu động và module

**Model:** Sonnet. **Mục tiêu:** menu dựng từ registry; thêm service FE chỉ cần một thư mục `web/src/modules/<svc>` (G1, §0.2).

**Files:**
- Create: `web/src/hub/registry/{useRegistry.ts,Menu.tsx}`, `web/src/hub/modules.ts`, `web/src/modules/core/{index.ts,OverviewPage.tsx}`
- Test: `web/tests/{Menu.test.tsx,modules.test.ts}`

**Interfaces:**
- `useRegistry()`: TanStack Query, key `["registry"]`, `refetchInterval: 10_000`, `refetchIntervalInBackground: false`, gọi `apiFetch("/api/core/v1/registry")`.
- Module: `web/src/modules/<svc>/index.ts` export default `HubModule = { name: string; routes: (parent: AnyRoute) => AnyRoute[] }`. `modules.ts` gom bằng `import.meta.glob("./../modules/*/index.ts", { eager: true })`.
- `Menu`: mỗi service một mục; `status === "unavailable"` → mục có `data-status="unavailable"`, `aria-disabled="true"`, badge chữ `unavailable`, không bấm được. Service có trong registry nhưng chưa có module FE → trang "Module chưa có giao diện" (`data-testid="module-missing"`).
- `core` module: route `/hub/core` (OverviewPage: tên user từ `/v1/me`, nút "Đăng xuất mọi thiết bị" gọi `logoutAll`).

- [x] **Bước 1: Viết test trước**

```ts
test("menu follows registry order", ...);
test("unavailable service is shown disabled with badge", async () => {
  const item = await screen.findByRole("link", { name: /Demo/ });
  expect(item).toHaveAttribute("data-status", "unavailable");
  expect(item).toHaveAttribute("aria-disabled", "true");
  expect(within(item).getByText("unavailable")).toBeVisible();
});
test("menu updates when registry changes on next poll", ...);       // fake timers, 10 s
test("service without frontend module shows placeholder", ...);
test("every module folder is registered", ...);                     // modules.ts có "core"
```

Kỳ vọng: FAIL.

- [x] **Bước 2: Code.** **Bước 3:** `make check`; `make e2e-up`, mở Hub thấy `Tổng quan` và `Demo`; `docker compose stop demo`, ≤ 30 s sau thấy `unavailable` (đo bằng đồng hồ, ghi vào `progress.md`).
- [x] **Bước 4: Commit** `feat(web): build menu from registry with module folders`.

**Lệnh kiểm tra:** `make web-check`, `make check`.
**Tiêu chí xong:** xanh; phép đo ≤ 30 s đã ghi.

---

### Task 13: Landing Astro + cảnh 3D đơn giản

**Model:** Sonnet, dùng skill `frontend-design`. **Mục tiêu:** landing công khai ở `/`, chữ nằm trong HTML, cảnh 3D tải lười, có bản 2D (§12.4). Phần 3D không chặn tiến độ: cảnh đầy đủ làm sau.

**Files:**
- Create: `landing/{package.json,astro.config.mjs,tsconfig.json,Dockerfile,nginx.conf,CREDITS.md}`, `landing/src/pages/index.astro`, `landing/src/components/{HeroScene.tsx,SceneFallback.astro}`, `landing/src/content/profile.ts`, `landing/public/{og.png,fallback.webp,robots.txt}`, `landing/tests/{scene-gate.test.ts,html.test.ts}`
- Modify: compose (service `landing`, `profiles: ["web"]`), Traefik (router `landing`: `PathPrefix(`/`)`, `priority: 1`, CSP riêng)

**Interfaces:**
- Nội dung (`profile.ts`): tên, một đoạn giới thiệu, 3 khu vực (Kỹ năng, Dự án, Liên hệ). **Claude viết bản nháp từ spec §0, Khánh sửa sau**, không chặn task.
- `index.astro`: mọi chữ ở HTML tĩnh; `<HeroScene client:visible />` bọc bởi `SceneFallback` (ảnh `fallback.webp`).
- `shouldRender3D(env: { webgl: boolean; reducedMotion: boolean; deviceMemory?: number }): boolean` (hàm thuần, trong `HeroScene.tsx` hoặc file riêng): false khi không có WebGL, `prefers-reduced-motion: reduce`, hoặc `deviceMemory < 4`.
- Cảnh: một "thành phố tương lai" dựng bằng primitive của three (hộp, trụ, ánh sáng), một nhân vật tự dựng bằng primitive, camera bay nhẹ theo cuộn trang. Không asset ngoài ở P1 (nên `CREDITS.md` ghi "chưa dùng asset bên ngoài"). Tổng JS + asset 3D ≤ 5 MB (test đọc `dist/`).
- SEO: `<title>`, `<meta name="description">`, OG tags (`og.png`), `sitemap` (`@astrojs/sitemap`), `lang="vi"`.

- [x] **Bước 1: Viết test trước**

```ts
test.each([
  [{ webgl: false, reducedMotion: false }, false],
  [{ webgl: true, reducedMotion: true }, false],
  [{ webgl: true, reducedMotion: false, deviceMemory: 2 }, false],
  [{ webgl: true, reducedMotion: false, deviceMemory: 8 }, true],
])("shouldRender3D(%o) is %s", (env, expected) => expect(shouldRender3D(env)).toBe(expected));

test("built html contains all text without javascript", () => { /* đọc dist/index.html: có tên, giới thiệu, 3 khu vực */ });
test("3d assets stay under 5 MB", () => { /* tổng kích thước dist/_astro/*.js liên quan three */ });
test("html has description and og tags", ...);
```

Kỳ vọng: FAIL.

- [x] **Bước 2: Code.** **Bước 3:** `make check`, `make build`, `make up profile=web`, mở `https://localhost:8443/`. Chạy Lighthouse mobile một lần (`npx -y lighthouse@latest https://localhost:8443/ --preset=perf --form-factor=mobile --chrome-flags="--ignore-certificate-errors --headless"` hoặc DevTools), ghi 3 điểm Performance / Accessibility / SEO vào `progress.md`. Mục tiêu §12.4: ≥ 80 / 90 / 90; chưa đạt thì ghi lại, không chặn P1.
- [x] **Bước 4: Commit** `feat(landing): add static landing with lazy 3d scene`.

**Lệnh kiểm tra:** `make web-check`, `make check`.
**Tiêu chí xong:** xanh; điểm Lighthouse đã ghi.

---

### Task 14: E2E Playwright và CI

**Model:** Sonnet. **Mục tiêu:** nghiệm thu P1 chạy tự động trên stack thật, cả ở CI.

**Files:**
- Create: `web/playwright.config.ts`, `web/e2e/{auth.spec.ts,registry.spec.ts,landing.spec.ts}`
- Modify: `Makefile`, `.github/workflows/ci.yml`

**Interfaces:**
- Playwright: chỉ `chromium`, `baseURL: https://localhost:8443`, `ignoreHTTPSErrors: true`, `retries: 0`, `workers: 1`, `trace: "retain-on-failure"`. User lấy từ `HUB_DEV_USERNAME`, `HUB_DEV_PASSWORD`.
- Make: `e2e`: `npm run e2e -w web`. Chạy sau `make e2e-up` và `make seed-dev-user`.
- `docker compose stop demo` trong test: Playwright gọi `child_process.execFileSync("docker", ["compose", "--env-file", ".env", "-f", "deploy/compose/compose.yaml", "stop", "demo"])`, `afterAll` start lại.
- CI (sau `make smoke`): `make e2e-up`, `make seed-dev-user`, `npx playwright install --with-deps chromium`, `make e2e`; khi fail thì `actions/upload-artifact` thư mục `web/test-results`. Thêm `make certs` và `make dev-keys` nếu chưa nằm trong `up`.

- [x] **Bước 1: Viết test**

```ts
test("login → menu → logout", async ({ page }) => {
  await page.goto("/hub/");
  await expect(page).toHaveURL(/\/hub\/login/);
  await login(page);
  await expect(page.getByRole("link", { name: "Tổng quan" })).toBeVisible();
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await expect(page).toHaveURL(/\/hub\/login/);
  await page.goto("/hub/core");
  await expect(page).toHaveURL(/\/hub\/login/);          // cookie đã bị xoá thật
});
test("reload keeps the session", ...);
test("stopped service shows unavailable within 30 s", async ({ page }) => {
  await login(page);
  await expect(menuItem(page, "Demo")).toHaveAttribute("data-status", "available");
  stopDemo();
  await expect(menuItem(page, "Demo")).toHaveAttribute("data-status", "unavailable", { timeout: 30_000 });
});
test("landing text is visible with javascript disabled", ...);   // context javaScriptEnabled: false
```

- [x] **Bước 2:** Chạy local `make e2e-up`, `make seed-dev-user`, `make e2e`. Kỳ vọng: xanh. Cố ý đổi tên mục menu tạm thời → đỏ, hoàn tác.
- [x] **Bước 3:** Push nhánh (hỏi Khánh), CI xanh, thời gian job ≤ 25 phút (ghi thời gian thật): 4m38s.
- [x] **Bước 4: Commit** `test(e2e): cover login, menu and unavailable service in ci`.

**Lệnh kiểm tra:** `make e2e`, `gh pr checks`.
**Tiêu chí xong:** xanh ở máy và CI.

---

### Task 15: Tổng kết P1 và review bảo mật auth

**Model:** Sonnet viết; Opus review qua `reviewer` (spec §11.7a: review bảo mật cuối P1). **Mục tiêu:** đóng phase đúng quy định, và Khánh qua được **điểm dừng bắt buộc #1** (§13).

**Files:**
- Modify: `docs/learn/{p1,p1-auth,harness}.md`, `docs/progress.md`, `docs/plan-p1.md`, `.claude/agents/reviewer.md` (nếu checklist thiếu mục auth)
- Create: `docs/notes/p1/task-*.md` còn thiếu

- [x] **Bước 1: `learn/p1.md`:** sơ đồ request đi qua gateway → core → DB; 5–10 đoạn code quan trọng (`file:dòng`, rà lại bằng `grep -n`); khái niệm mới (ASGI, contextvars, lifespan, `TaskGroup`, Alembic async, TanStack Query, Astro island) so với Spring; lỗi thường gặp; thứ tự nên đọc.
- [x] **Bước 2: `learn/p1-auth.md` hoàn chỉnh** theo §3.4: sơ đồ login / refresh / verify / rotation; đoạn code then chốt có `# LEARN:` / `# WATCH:` / `# JAVA≈:`; bảng lỗi bảo mật → test đang chặn; bảng 8 test bắt buộc P1.
- [x] **Bước 3: Review bảo mật.** `git diff main...HEAD > .claude/tmp/review.diff` (gồm mọi mốc đã merge: dùng `git diff <commit trước Task 1>...HEAD`), gọi `reviewer` với yêu cầu tập trung: auth (§3.4 từng dòng), Review Focus 1–5, cấu hình Traefik, quyền DB, secret trong log. Sửa mọi mục "chặn merge" (test đỏ trước). Sau đó `/code-review`. *(Reviewer Opus và `/code-review` PR #4 đã chạy; kết quả ở `notes/p1/task-15-review.md`.)*
- [x] **Bước 4: Tổng kết harness** (§11.7d) trong `harness.md`: số liệu từ `progress.md`, hiệu quả hai hook mới, lần sau làm khác.
- [x] **Bước 5:** Commit `docs: close out P1`, PR, CI xanh. **Dừng:** Khánh đọc `p1-auth.md` và hỏi xong mới bắt đầu P2.

**Lệnh kiểm tra:** `make check`, `make smoke`, `make e2e`, `gh pr checks`.
**Tiêu chí xong:** toàn bộ bảng nghiệm thu dưới đây được tick, có bằng chứng trong `progress.md`.

## Nghiệm thu P1 (đối chiếu spec §9)

- [x] Mọi test auth P1 §3.4 xanh: hết hạn / sai chữ ký / sai `aud` / sai `iss` (Task 6), thiếu scope → 403 (Task 6), refresh rotation, dùng lại → huỷ chuỗi, logout-all (Task 8), JWKS xoay key (Task 6, 7), backoff theo IP (Task 9), CSRF `Origin` lạ (Task 8).
- [x] E2E: login → thấy menu → logout (Task 14)
- [x] Tắt 1 service giả thì menu báo `unavailable` trong ≤ 30 s (Task 14)
- [x] CORS lạ bị chặn (Task 5)
- [x] Login vượt rate limit trả 429 (Task 5 gateway, Task 9 backoff)
- [x] TLS chạy local, cert tự ký (Task 5)
- [x] Landing có chữ và cảnh 3D đơn giản (Task 13)
- [x] Harness P1: hook ruff + test, hook `verifier`, lần đầu dùng `reviewer` cho auth (Task 2, 15)
- [x] Việc mang sang từ P0 đã đóng (Task 1, 2, 4)
- [x] ADR-002, 003, 006; `docs/learn/p1.md`, `p1-auth.md`, `harness.md` mục P1, `docs/notes/p1/` (Task 15)
- [x] CI xanh trên PR cuối (PR #4, job `check` 4m38s)

---

## Chỗ spec còn mơ hồ cho P1

Khánh chốt toàn bộ ngày 18/12/2026: #1–4 qua câu hỏi, #5–21 theo đề xuất.

| # | Chỗ mơ hồ | Đề xuất |
|---|---|---|
| ✅ 1 | §3.3 cache manifest 30 s, nhưng §9 đòi `unavailable` trong ≤ 30 s; cache 30 s cộng chu kỳ SPA thì trễ > 30 s. | Cache 15 s, SPA hỏi lại 10 s, timeout 2 s ⇒ ≤ 27 s. Coi 30 s ở §3.3 là trần. Ghi ADR-006. |
| ✅ 2 | §3.1 giao gateway tạo `X-Request-Id`, nhưng Traefik v3 không có middleware sẵn (chỉ plugin cộng đồng). | Service tạo trong `hub_common.web`, Traefik chỉ ghi header vào access log. Ghi ADR-002. |
| ✅ 3 | §6 thư viện JWT. | PyJWT[crypto]. |
| ✅ 4 | §6 landing: Astro hay Vite SSG. | Astro. |
| ✅ 5 | §3.2 có `/api/core/v1/public/*` (nội dung landing), nhưng §12.4 đòi chữ nằm trong HTML tĩnh. | P1 để nội dung trong source của `landing`; endpoint `public/*` hoãn đến khi có nội dung động. |
| ✅ 6 | §3.4 "Quan sát auth": metric 401/403/backoff/reuse, nhưng Prometheus đến P5. | P1 ghi log có cấu trúc và audit; counter Prometheus thêm ở P5. |
| ✅ 7 | Scope cho P1 chưa có tên. | `hub:read` cho `/v1/me` và `/v1/registry`; scope lưu ở cột `users.scopes`. Scope của service khác thêm theo phase. |
| ✅ 8 | Tạo user đầu tiên thế nào (chỉ 1 người dùng). | CLI `create-user` idempotent; dev có `make seed-dev-user` đọc `HUB_DEV_*` từ `.env`. |
| ✅ 9 | Khoá ký JWT lưu đâu trước khi có SOPS (P6). | `var/keys/core/` (git ignore, deny `Read`), mount read-only vào `core`. |
| ✅ 10 | "TLS chạy local": cert nào, domain nào. | Cert tự ký do `make certs` tạo (thư viện `cryptography`), `localhost`, cổng 8443. Không dùng mkcert (phải cài trust store trên Windows). Trình duyệt sẽ cảnh báo. |
| ✅ 11 | HSTS nằm trong "security headers", nhưng HSTS trên `localhost` ép HTTPS cho mọi cổng localhost của máy. | Không gửi HSTS ở dev; bật ở P6 theo môi trường. |
| ✅ 12 | §6 không nói công cụ lint FE và trình quản lý package. | npm workspaces (không cần cài thêm), Biome cho lint + format (một công cụ, không phụ thuộc TS API). |
| ✅ 13 | ADR-005 ghi TypeScript 7.0, nhưng `@astrojs/check` chưa hỗ trợ TS 7. | TypeScript 6.0.3 cho cả repo; cập nhật ADR-005. |
| ✅ 14 | "Tắt 1 service giả": service nào. | `demo` = nginx trả `manifest.json`, profile `e2e`, chỉ có trong `registry.e2e.yaml`. Không phải code production. |
| ✅ 15 | §8 "chỉ bật service đang làm": service nào luôn chạy. | Postgres, Traefik, `core`, `core-migrate` luôn chạy; `web`, `landing` ở profile `web`; `demo` ở profile `e2e`. |
| ✅ 16 | Coverage 70% cho FE đo bằng gì. | Vitest coverage v8 với threshold 70; `coverage_gate` vẫn chỉ cho Python. |
| ✅ 17 | "IP lạ" (§3.4 Notifier) định nghĩa thế nào. | IP không có trong 20 lần đăng nhập thành công gần nhất của user. |
| ✅ 18 | CSRF "các endpoint dùng cookie": login có tính không. | Có: `login`, `refresh`, `logout` đều kiểm `Origin` (chặn cả login CSRF). |
| ✅ 19 | Lighthouse ≥ 80/90/90 có là tiêu chí P1 không. | Đo một lần và ghi lại, không chặn P1 (§12.4: phần 3D không chặn P1). |
| ✅ 20 | Tên package Python của service `core` (`src/core/`) dễ trùng tên chung. | Import package `core`, tên dist `hub-core`. |
| ✅ 21 | Nhịp PR cho phase lớn. | 5 mốc A–E, mỗi mốc một PR (bảng ở đầu plan). |
