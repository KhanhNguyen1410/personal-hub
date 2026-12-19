# P2 Learning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: dùng `superpowers:executing-plans` để làm từng task (không dùng subagent-driven, vì spec §11.7b yêu cầu code ở phiên chính). Mỗi task một phiên. Các bước dùng checkbox (`- [ ]`).

> Trạng thái: **CHỜ KHÁNH DUYỆT** (lập 19/12/2026).

**Goal:** Service `learning` chạy thật sau gateway với task kanban, note markdown và tài liệu upload, dùng được từ Hub; service thứ hai này cũng là phép thử đầu tiên cho "service lỗi độc lập" (G2).

**Architecture:** `services/learning` cùng khung hexagonal với `core`, tự verify JWT bằng `JWKSClient`, schema và role Postgres riêng, không gọi `core` trong đường xử lý request (trừ tải JWKS). File tài liệu nằm trên volume sau port `Storage`, Postgres chỉ giữ metadata. FE là module `web/src/modules/learning`, gắn vào menu qua manifest.

**Tech Stack:** như P1. Thêm: hypothesis 6.177 (dev), `@hello-pangea/dnd` 18.0, `react-markdown` 10.1, `remark-gfm` 4.0. Đã kiểm trên PyPI và npm ngày 19/12/2026.

**Spec:** `docs/spec.md` v1.7: §1 (G1, G2), §3.2–3.4, §4 (learning), §9 (P2), §10.5–10.7, §11.6–11.7, §12.1–12.2.

## Global Constraints

- Mọi ràng buộc ở "Global Constraints" của `docs/plan-p0.md` và `docs/plan-p1.md` vẫn áp dụng.
- Scope: `learning:read` cho mọi GET dưới `/v1`, `learning:write` cho POST, PUT, DELETE. Không có cột owner (bảng mơ hồ #1).
- Endpoint danh sách nhận `limit` (mặc định 50, từ 1 đến 100) và `cursor`, trả `{"items": [...], "next_cursor": string | null}` (§12.1).
- Lỗi theo RFC 9457, `type` dạng `urn:hub:problem:<slug>`. Slug của từng lỗi ở mục "Hợp đồng API".
- Sửa bằng `PUT` thay toàn bộ field được sửa, không `PATCH`: tránh phải phân biệt "field null" với "không gửi field".
- Độ dài tối đa: tiêu đề 200, mô tả task 10 000, thân note 200 000, tên tài liệu 255 ký tự. File tối đa 20 MiB (20 971 520 byte).
- Quy tắc nội dung (độ dài, ký tự cấm) nằm **một chỗ** ở `learning/domain/text.py`; schema Pydantic chỉ khai báo kiểu.
- Đọc và xoá đơn giản: router gọi thẳng port của repository (như `core/adapters/http/me.py`). Ghi có quy tắc: một use case mỗi hành động.
- Copy khung từ `core` sang `learning` (health, `env.py`, Dockerfile, fixture Postgres) là **chủ ý**: mới lặp lần 2, spec §10.6 chỉ trừu tượng hoá từ lần 3 (trading, P4).
- `learning` không import `core` và ngược lại. Compose: `learning` **không** `depends_on: core`.
- Thêm dependency (`uv add`, `npm install`) là lệnh `ask`: nói rõ package và lý do.
- `.claude/settings.json` có thể bị auto mode chặn sửa. Plan này không cần sửa file đó.

## Review Focus

Năm tình huống spec ngầm đòi hỏi và dễ gây lỗi nhất. Mỗi dòng có test ở task sở hữu nó.

1. **Sửa cùng một note hoặc task ở hai tab**: lần lưu sau phải bị báo xung đột (409) và chữ đang gõ còn nguyên, không đè mất bản kia. BE Task 3, 4; FE Task 6, 7.
2. **`core` chết, hoặc `learning` khởi động trước `core`**: đã có khoá thì vẫn phục vụ; chưa từng có khoá thì trả 503, không trả 401 (401 làm SPA đá Khánh ra trang login). Task 2, 8.
3. **Upload đứt giữa chừng, quá cỡ, hoặc tên file lạ** (`../../x`, tiếng Việt, dấu `"`, CRLF): không để lại file rác, không ghi ra ngoài thư mục, tải về đúng tên. Task 5.
4. **Ký tự NUL hoặc chuỗi chỉ có khoảng trắng** trong tiêu đề và nội dung: 422, không phải 500 từ Postgres. Task 3.
5. **Kéo thả dồn dập hoặc đồng thời vào cùng một khe**: thứ tự vẫn nhất quán, không trùng vị trí, không mất task. Task 3.

## Quy trình mở và đóng mỗi task

Giống P1, với `docs/learn/p2.md` (viết trong lúc làm) và `docs/notes/p2/task-NN-<tên>.md`. Thêm:

- Task FE: chạy `npm run test -w web`, dán dòng FAIL vào `progress.md` **trước** khi viết code (bài học Task 11 P1).
- Mỗi task một phiên, xong thì `/clear`. Gọi `verifier` ở cuối Task 2, 5, 8.

**Nhánh:** cả phase trên `p2-learning`, mỗi task một commit, Khánh merge một lần cuối phase. Hỏi Khánh trước mỗi lần push. Nhánh này tách từ `p1-review-followups`, nên merge nhánh đó vào `main` trước.

## Tổng quan task

| # | Task | Model | Phụ thuộc |
|---|---|---|---|
| 0 | Backoff đăng nhập hết check-then-act | Sonnet (Opus nếu fail 2 lần) | – |
| 1 | Harness P2: `CLAUDE.md` theo service, skill quy ước, skill đóng phase | Sonnet | 0 |
| 2 | Khung `learning`: health, manifest, auth, Docker, route, registry | Sonnet | 1 |
| 3 | `learning` BE 1: task kanban, phân trang | Sonnet (Opus nếu fail 2 lần) | 2 |
| 4 | `learning` BE 2: note | Sonnet | 3 |
| 5 | `learning` BE 3: tài liệu và `Storage` | Sonnet | 3 |
| 6 | FE 1: menu con, bảng kanban | Sonnet | 3 |
| 7 | FE 2: note và tài liệu | Sonnet | 4, 5, 6 |
| 8 | Smoke G2, e2e, CI | Sonnet | 7 |
| 9 | Skill `/new-service`, `/new-endpoint`, tổng kết P2 | Sonnet viết, Opus review | 8 |

## Cấu trúc file sau P2 (phần mới)

```
.claude/skills/{code-conventions,phase-close,new-service,new-endpoint}/SKILL.md
services/core/CLAUDE.md
services/learning/  CLAUDE.md  pyproject.toml  Dockerfile  alembic.ini
  migrations/versions/{0001_baseline,0002_tasks,0003_notes,0004_documents}.py
  src/learning/
    settings.py  bootstrap.py  py.typed
    domain/       errors.py  text.py  ordering.py  tasks.py  notes.py  documents.py
    application/  ports.py  paging.py  tasks.py  notes.py  documents.py
    adapters/http/     health.py  manifest.py  paging.py  tasks.py  notes.py  documents.py  problems.py
    adapters/db/       tables.py  tasks.py  notes.py  documents.py
    adapters/storage/  local.py
  tests/{support,unit,integration,smoke}/
web/src/modules/learning/  index.ts  api.ts  KanbanPage.tsx  ordering.ts  TaskPage.tsx
                           NotesPage.tsx  NotePage.tsx  DocumentsPage.tsx
web/e2e/learning.spec.ts
docs/adr/008-file-storage.md  docs/learn/p2.md  docs/notes/p2/
```

## Hợp đồng API của `learning`

Public là `/api/learning/v1/...`; gateway strip `/api/learning`.

| Method và path | Body → kết quả |
|---|---|
| `GET /v1/tasks?status=&limit=&cursor=` | `status` bắt buộc (`todo`, `doing`, `done`) → trang `Task`, theo vị trí trong cột |
| `POST /v1/tasks` | `{title, description?="", due_date?=null, status?="todo"}` → 201 `Task`, nằm **đầu** cột |
| `GET /v1/tasks/{id}` | → `Task` |
| `PUT /v1/tasks/{id}` | `{title, description, due_date, version}` → `Task` |
| `POST /v1/tasks/{id}/move` | `{status, after_id}`; `after_id: null` là đầu cột → `Task` |
| `DELETE /v1/tasks/{id}` | → 204 |
| `GET /v1/notes?limit=&cursor=` | → trang `NoteSummary` (không có `body`), mới sửa trước |
| `POST /v1/notes` · `GET /v1/notes/{id}` | `{title, body?=""}` → 201 `Note` · → `Note` |
| `PUT /v1/notes/{id}` · `DELETE` | `{title, body, version}` → `Note` · → 204 |
| `GET /v1/documents?limit=&cursor=` | → trang `Document`, mới tạo trước |
| `POST /v1/documents?name=<tên>` | body là byte thô của file → 201 `Document` |
| `PUT /v1/documents/{id}` · `DELETE` | `{name}` → `Document` · → 204 |
| `GET /v1/documents/{id}/content` | → byte, `Content-Disposition: attachment` |

- `Task`: `id, title, description, status, due_date, version, created_at, updated_at` (không lộ `position`).
- `Note`: `id, title, body, version, created_at, updated_at`. `NoteSummary`: như `Note`, bỏ `body`.
- `Document`: `id, name, content_type, size_bytes, sha256, created_at`.

| Exception (`learning.domain.errors`, gốc `LearningError`) | Status | Slug |
|---|---|---|
| `NotReadyError` | 503 | `not-ready` |
| `InvalidText` | 422 | `invalid-text` |
| `InvalidCursor` | 400 | `invalid-cursor` |
| `TaskNotFound`, `NoteNotFound`, `DocumentNotFound` (con của `NotFoundError`) | 404 | `not-found` |
| `VersionConflict` | 409 | `version-conflict` |
| `AnchorNotInColumn` | 409 | `stale-position` |
| `DocumentTooLarge` | 413 | `document-too-large` |
| `EmptyDocument` | 422 | `empty-document` |
| `StoredFileMissing` | 500 | `stored-file-missing` |

---

## Task 0: Chuyển từ review P1

Việc đầu tiên của phase, trước mọi task Learning.

- [ ] **Bước 1: Backoff đăng nhập hết check-then-act.** Hiện `Login._refuse_if_blocked` rồi `record_failure`
  (`services/core/src/core/application/login.py`): N request song song qua cổng trước lần thất bại thứ 3,
  Traefik burst 10 nên mỗi chu kỳ thử được ~10 mật khẩu thay vì 1. Viết test đỏ trước (N request song song
  vào cùng IP, đếm số lần argon2 chạy / số request không bị 429), rồi sửa: khoá dòng `login_attempts`
  (`SELECT ... FOR UPDATE`) trước argon2, hoặc giới hạn đồng thời theo IP. Chọn một, ghi lý do vào notes.

**Cách làm, chốt khi lập plan (làm rõ cho Bước 1):** khoá dòng trước argon2, nhưng **không giữ khoá trong lúc argon2 chạy**. Một transaction ngắn khoá dòng, từ chối nếu đang bị chặn, ngược lại **ghi trước một lần thất bại** rồi commit; sau đó mới chạy argon2; đăng nhập đúng thì `clear`. Lý do: giữ khoá qua argon2 thì mỗi request chờ chiếm một connection (pool chỉ có 7), chính là một đường DoS; giới hạn đồng thời trong process thì sai khi có nhiều process.

**Files:**
- Modify: `services/core/src/core/{domain/backoff.py,application/ports.py,application/login.py,adapters/db/login_attempts.py}`
- Modify: `services/core/tests/support/core_fakes.py`, `services/core/tests/unit/{test_backoff,test_login_backoff}.py`, `services/core/tests/integration/{conftest,test_login_attempts}.py`
- Modify: `docs/learn/p1-auth.md`, `docs/notes/p1/task-15-review.md` (đánh dấu mục 1 đã sửa). Create: `docs/notes/p2/task-00-backoff.md`

**Interfaces:**
- Produces: `core.domain.backoff.active_block(state: AttemptState | None, now: datetime) -> datetime | None`: `blocked_until` nếu còn lớn hơn `now`, ngược lại `None`.
- Produces: port `LoginAttempts` còn đúng hai method, bỏ `get` và `record_failure`:
  - `async def reserve(self, ip: str, *, now: datetime) -> datetime | None`: atomic. Đang bị chặn thì trả `blocked_until` và **không đếm**; ngược lại ghi `next_state(previous, now)` và trả `None`.
  - `async def clear(self, ip: str) -> None`.

- [ ] **Bước 1a: Viết test.** `PasswordsSpy.verify` thêm `await asyncio.sleep(0)` ở đầu (thiếu nó thì `gather` chạy tuần tự và test xanh giả).

```python
# test_login_backoff.py
async def test_parallel_guesses_run_argon2_at_most_three_times(login, passwords_spy) -> None:
    results = await asyncio.gather(
        *(login("khanh", "wrong", ip=BAD_IP) for _ in range(10)), return_exceptions=True
    )
    assert passwords_spy.verify_calls == 3
    assert sum(isinstance(r, LoginBlocked) for r in results) == 7

# test_backoff.py
def test_active_block_ends_exactly_at_blocked_until() -> None: ...   # now == blocked_until → None

# test_login_attempts.py (integration): thay test_concurrent_failures_are_all_counted
async def test_concurrent_reservations_admit_three_and_refuse_the_rest(api) -> None:
    # gather 5 lần reserve cùng `now` → đúng 3 None, 2 datetime; consecutive_failures trong DB == 3
async def test_parallel_wrong_passwords_over_http_get_three_401_then_429(api) -> None:
    # gather 10 POST /v1/auth/login sai mật khẩu → Counter({429: 7, 401: 3})
async def test_reserve_racing_with_clear_never_fails(api) -> None:
    # gather 20 reserve xen 20 clear cùng IP → không exception nào
```

  `test_state_survives_between_calls_and_clears` và `test_unparseable_ip_is_refused_instead_of_pooled` chuyển sang `reserve`, đọc trạng thái bằng SQL. Thêm `core.login_attempts` vào câu `TRUNCATE` của fixture `engine`: hiện thiếu, nên IP bị chặn ở test này có thể lọt sang test sau.

- [ ] **Bước 1b: Chạy** `make test s=core`. Sửa test trước, chưa sửa code: test song song ở unit phải đỏ với `verify_calls == 10`, test HTTP đỏ với số 401 > 3. Dán hai dòng đỏ vào `progress.md`.
- [ ] **Bước 1c: Code.** `SqlLoginAttempts.reserve`: một câu `INSERT ... ON CONFLICT (ip) DO UPDATE SET ip = login_attempts.ip RETURNING ...` vừa tạo vừa khoá dòng (`# WATCH:` cách cũ `INSERT ... DO NOTHING` rồi `SELECT FOR UPDATE` có khe cho `clear` xoá dòng ở giữa, gây `NoResultFound` → 500). Dòng mới có `consecutive_failures = 0`, coi là `previous = None`. `Login.__call__`: gọi `reserve` đầu tiên; bị chặn thì audit `login_blocked` và ném `LoginBlocked`; sai mật khẩu thì chỉ audit, không đếm nữa. Comment `# LEARN:` vì sao ghi thất bại trước.
- [ ] **Bước 1d:** `make build`, `make up`, `make seed-dev-user`, `make check`, `make smoke`. Kỳ vọng: xanh, gồm `test_spoofed_forwarded_for_does_not_escape_backoff`.
- [ ] **Bước 2: Commit** `fix(core): count a login attempt before checking the password`.

**Lệnh kiểm tra:** `make test s=core` (3 lần liên tiếp), `make check`, `make smoke`.
**Tiêu chí xong:** 10 request song song chỉ chạy argon2 3 lần; có bằng chứng đỏ trước sửa; notes ghi lý do chọn và giới hạn (hai request đúng mật khẩu đến cùng lúc sau 2 lần sai: một cái nhận 429).

---

### Task 1: Harness P2

**Model:** Sonnet. **Mục tiêu:** có `CLAUDE.md` theo service và skill quy ước **trước** khi viết service thứ hai (spec §10.6, §11.6, §11.7e P2).

**Files:**
- Create: `services/core/CLAUDE.md`, `.claude/skills/code-conventions/SKILL.md`, `.claude/skills/phase-close/SKILL.md`
- Modify: `tools/hub_tools/tests/unit/test_harness.py`, `docs/learn/harness.md`

**Interfaces:**
- Produces: `services/<svc>/CLAUDE.md` ≤ 60 dòng, đúng các mục: "Việc của service", "Bản đồ file", "Lệnh riêng", "Bất biến không được phá", "Chỗ dễ sai". Với `core`, mục bất biến gồm: refresh token chỉ lưu hash, `consume` là một thao tác atomic, `reserve` chạy trước argon2, sai username và sai mật khẩu không phân biệt được, `repr` không lộ hash.
- Produces: skill `code-conventions`, `description` nêu rõ "dùng khi viết hoặc sửa code Python hay React của repo này". Nội dung: cặp "nên / không nên" cho port, use case, adapter, router, test, exception, async, config (spec §10.7), **trích từ code có sẵn kèm `file:dòng`**, không bịa ví dụ; một mục FE (TDD: dán dòng FAIL trước; gọi API qua `apiFetch`; không `localStorage`). ≤ 150 dòng.
- Produces: skill `phase-close`, frontmatter `disable-model-invocation: true`. Các bước: chạy `make check`, `make smoke`, `make e2e`; đối chiếu bảng nghiệm thu của `plan-pX.md`; rà `file:dòng` trong `learn/` bằng `grep -n`; ghi `progress.md`, `learn/pX.md`, `notes/pX/`, `harness.md`; tạo `review.diff` và gọi `reviewer`. Không push.

- [ ] **Bước 1: Viết test** trong `test_harness.py`:

```python
SERVICES = sorted(p.parent for p in (REPO_ROOT / "services").glob("*/pyproject.toml"))
SKILLS = sorted((REPO_ROOT / ".claude/skills").glob("*/SKILL.md"))

@pytest.mark.parametrize("service", SERVICES, ids=lambda p: p.name)
def test_every_service_has_a_short_claude_md(service: Path) -> None:
    assert len((service / "CLAUDE.md").read_text(encoding="utf-8").splitlines()) <= 60

def test_expected_skills_exist() -> None:
    assert {p.parent.name for p in SKILLS} >= {"code-conventions", "phase-close"}

@pytest.mark.parametrize("skill", SKILLS, ids=lambda p: p.parent.name)
def test_skill_frontmatter_matches_its_folder(skill: Path) -> None:
    meta = load_frontmatter(skill)
    assert meta["name"] == skill.parent.name
    assert meta["description"]
```

  Chạy `make test s=hub_tools`. Kỳ vọng: FAIL vì thiếu `services/core/CLAUDE.md` và thiếu skill.
- [ ] **Bước 2: Viết** ba file theo Interfaces. `load_frontmatter` tách bằng `---\n`, nên thân skill không dùng `---` trước phần frontmatter đóng.
- [ ] **Bước 3: Thử thật** bằng `claude -p` mới, mỗi phép một phiên, ghi kết quả vào `harness.md` mục P2: (a) "Viết port và fake cho một repository note" → skill `code-conventions` có được gọi không; (b) hỏi về bất biến của refresh token khi đang làm với file trong `services/core/` → câu trả lời dùng `services/core/CLAUDE.md`. Skill không tự kích hoạt thì sửa `description` và thử lại một lần.
- [ ] **Bước 4: Đọc lại số đo P0–P1** (bảng trong `harness.md`) và ghi 3–5 dòng: vấn đề lặp lại là gì, P2 chỉnh gì.
- [ ] **Bước 5: Commit** `chore(harness): add per-service guide and project skills`.

**Lệnh kiểm tra:** `make check`.
**Tiêu chí xong:** test xanh; hai phép thử có kết quả ghi lại thật (kể cả khi không như mong đợi).

---

### Task 2: Khung service `learning`

**Model:** Sonnet. **Mục tiêu:** `learning` chạy sau gateway, verify token thật của `core`, hiện trong menu Hub (chưa có tính năng).

**Files:**
- Create: `services/learning/` gồm `CLAUDE.md`, `pyproject.toml`, `Dockerfile`, `alembic.ini`, `migrations/{env.py,script.py.mako,versions/0001_baseline.py}`, `src/learning/{__init__,settings,bootstrap}.py`, `py.typed`, `domain/errors.py`, `adapters/http/{health,manifest,problems}.py` và các `__init__.py`
- Create: `services/learning/tests/{support/learning_api.py,unit/test_health.py,unit/test_manifest.py,integration/{conftest,test_migrations,test_auth}.py,smoke/test_learning_through_gateway.py}`
- Modify: `libs/hub_common/src/hub_common/auth/{__init__,errors,keys,dependencies}.py` + `libs/hub_common/tests/unit/{test_jwks_client,test_require_scope}.py`
- Modify: `pyproject.toml`, `uv.lock`, `.importlinter`, `services/core/Dockerfile`, `deploy/compose/compose.yaml`, `deploy/registry.yaml`, `deploy/registry.e2e.yaml`, `deploy/traefik/dynamic/{routes,middlewares}.yaml`, `Makefile`, `.env.example`, `.github/workflows/ci.yml`, `tools/hub_tools/tests/unit/test_ci_workflow.py`, `docs/adr/003-own-auth.md`

**Interfaces:**
- Produces: `hub_common.auth.KeysUnavailable(AuthError)`: `JWKSClient.get_key` ném khi **chưa từng** tải được khoá nào (`self._fetched_at is None` sau khi thử). `install_auth` map sang 503, slug `auth-keys-unavailable`, header `Retry-After: 5`. Có khoá rồi mà `kid` lạ thì vẫn `InvalidToken` (401).
- Produces: `JWKSClient`: khi chưa có khoá nào, khoảng cách tối thiểu giữa hai lần thử là `cold_retry_seconds: float = 1` thay vì 30. Nếu không, `learning` lên trước `core` sẽ từ chối mọi request trong 30 s.
- Produces: `LearningSettings` (prefix `HUB_LEARNING_`, frozen): `log_level: str = "INFO"`, `readiness_timeout_seconds: PositiveInt = 2`. Task 5 thêm `files_dir`, `max_upload_bytes`.
- Produces: `create_app(settings: LearningSettings | None = None, database: DatabaseSettings | None = None, auth: AuthSettings | None = None, keys: KeySource | None = None) -> FastAPI`. Không truyền `keys` thì dùng `JWKSClient` với `auth.jwks_url` và `httpx.AsyncClient` đóng ở lifespan.
- Produces: `learning.adapters.http.problems.PROBLEMS: dict[type[Exception], ProblemSpec]`, đúng bảng "Hợp đồng API"; mỗi task thêm dòng của mình.
- Produces: `GET /manifest` → name `learning`, version của dist `hub-learning`, menu theo thứ tự: `Kanban` `/hub/learning/tasks`, `Ghi chú` `/hub/learning/notes`, `Tài liệu` `/hub/learning/documents`.
- Produces: `GET /v1/ping` (scope `learning:read`) → `{"status": "ok"}`. Chỉ để kiểm auth khi chưa có endpoint thật; **Task 3 xoá nó** và đổi test sang `/v1/tasks`.
- Produces (test): `learning_api.LearningApi` có `client: AsyncClient` (token mặc định đủ hai scope), `engine`, `tokens: TokenFactory`, `auth(*scopes: str) -> dict[str, str]`. Fixture `api`, `engine`, `migrated_database`, `learning_database` theo mẫu `services/core/tests/integration/conftest.py`; `keys=tokens.key_source()`.

**Cấu hình (giá trị chính xác):**
- `pyproject.toml` gốc: `hub-learning = { workspace = true }`, thêm `hub-learning` vào dev group; `mypy_path` và `pythonpath` thêm `services/learning/src` (chỉ `mypy_path`) và `services/learning/tests/support` (cả hai).
- `.importlinter`: thêm `learning` vào `root_packages`; contract `learning-layers`, `learning-domain-is-pure` giống của core; thêm `learning` vào `no-test-helpers-in-production`; contract mới `services-are-independent` (type `independence`, modules `core`, `learning`).
- Cả hai Dockerfile chép `pyproject.toml` của **mọi** thành viên workspace trước `uv sync --locked`: Dockerfile của `core` thêm `COPY services/learning/pyproject.toml services/learning/pyproject.toml`. `# WATCH:` thiếu dòng này thì build `core` hỏng vì lockfile không khớp workspace.
- Compose: `learning-migrate` và `learning` theo mẫu core, `profiles: ["learning"]`, `image: personal-hub-learning:dev`, `mem_limit: 160m`, role `learning_svc`, `HUB_AUTH_JWKS_URL: http://core:8000/.well-known/jwks.json`, `HUB_AUTH_ISSUER: ${HUB_CORE_ISSUER:-http://localhost}`, healthcheck `/health/ready`. `depends_on` chỉ `postgres` và `learning-migrate`. Không publish cổng.
- Traefik: router `learning-api`, rule ``PathPrefix(`/api/learning/v1`)``, priority 10, middlewares `[api-ratelimit, strip-learning, security-headers, cors]`; middleware `strip-learning` prefix `/api/learning`; service `http://learning:8000`.
- Registry (cả hai file): `{name: learning, url: "http://learning:8000", title: "Học tập", icon: book, order: 10}`.
- Makefile: `seed-dev-user` thêm `--scope learning:read --scope learning:write`; `e2e-up` thêm `--profile learning`; `down` và `db-reset` dùng `$(COMPOSE) --profile "*" down ...` (hiện `down` bỏ sót container thuộc profile). Help của `up`: ví dụ `profile="web learning"`.
- CI: `make up profile="web learning"`; sửa hằng `up` trong `test_ci_workflow.py`.

- [ ] **Bước 1: Viết test**

```python
# hub_common/test_jwks_client.py
async def test_no_keys_ever_fetched_raises_keys_unavailable(...) -> None: ...      # 1 lần GET lỗi → KeysUnavailable
async def test_cold_client_retries_after_one_second(...) -> None: ...              # core lên lại, clock +1 → lấy được khoá
async def test_unknown_kid_with_known_keys_is_still_invalid_token(...) -> None: ...
# hub_common/test_require_scope.py
async def test_missing_keys_are_503_with_retry_after(...) -> None: ...

# learning/integration/test_auth.py: gọi GET /v1/ping
async def test_ping_without_token_is_401(api) -> None: ...
async def test_ping_with_only_hub_read_is_403(api) -> None: ...
async def test_ping_with_learning_read_is_200(api) -> None: ...

# learning/integration/test_migrations.py: theo mẫu core; version_rows == [("learning", "alembic_version")]
# learning/unit/test_manifest.py
async def test_manifest_lists_the_three_pages_in_order() -> None: ...

# learning/smoke/test_learning_through_gateway.py
async def test_dev_user_token_from_core_is_accepted_by_learning(gateway) -> None: ...   # login thật → /api/learning/v1/ping 200
async def test_registry_lists_learning_as_available(gateway) -> None: ...              # chờ tối đa 20 s vì cache manifest 15 s
```

  Đổi test JWKS cũ nào đang khẳng định "chưa có khoá → InvalidToken" sang `KeysUnavailable`. Chạy `make test s=hub_common`, `make test s=learning`: FAIL.
- [ ] **Bước 2: Code** `hub_common` trước (xanh), rồi service, rồi cấu hình.
- [ ] **Bước 3: Chạy thật:** `make check`, `make build`, `make up profile="web learning"`, `make seed-dev-user`, `docker compose --env-file .env -f deploy/compose/compose.yaml restart core` (registry chỉ đọc lúc khởi động), `make smoke`. Mở Hub: menu có "Học tập" và trang báo "Module chưa có giao diện". `make down` rồi `docker ps`: không còn container nào của project.
- [ ] **Bước 4: Docs:** `services/learning/CLAUDE.md`; ADR-003 thêm đoạn vì sao 503 thay 401; `notes/p2/task-02-*.md` **liệt kê đủ mọi file phải sửa khi thêm một service** (đầu vào của skill Task 9).
- [ ] **Bước 5: Commit** `feat(learning): add the service skeleton behind the gateway`.

**Lệnh kiểm tra:** `make check`, `make up profile="web learning"`, `make smoke`.
**Tiêu chí xong:** token thật của `core` được `learning` chấp nhận qua gateway; import-linter báo thêm contract và 0 broken; menu hiện "Học tập"; `make down` dọn sạch.

---

### Task 3: Task kanban (BE) và phân trang

**Model:** Sonnet. **Mục tiêu:** CRUD và di chuyển task trên Postgres thật, thứ tự đúng kể cả khi đồng thời; nền phân trang dùng lại cho Task 4, 5.

**Files:**
- Create: `src/learning/domain/{text,ordering,tasks}.py`, `application/{ports,paging,tasks}.py`, `adapters/db/{tables,tasks}.py`, `adapters/http/{paging,tasks}.py`, `migrations/versions/0002_tasks.py`
- Create: `tests/unit/{test_text,test_ordering,test_paging,test_tasks}.py`, `tests/integration/{test_tasks_api,test_task_ordering}.py`, `tests/support/learning_fakes.py`
- Modify: `bootstrap.py`, `domain/errors.py`, `adapters/http/problems.py`, `tests/integration/{conftest,test_migrations,test_auth}.py`, smoke test; xoá `/v1/ping`. Root: `uv add --dev hypothesis`

**Interfaces:**
- `domain/text.py`: `clean_line(raw: str, *, field: str, max_length: int) -> str` (NFC, `strip`; `InvalidText` nếu rỗng, quá dài, hoặc có ký tự nhóm Unicode `Cc`/`Cs`) và `clean_markdown(raw: str, *, field: str, max_length: int) -> str` (CRLF → LF, được rỗng; `InvalidText` nếu quá dài, có `\x00` hoặc `Cs`). Thông điệp lỗi nêu `field` và giới hạn, không lặp lại nội dung. Hằng `TITLE_MAX = 200`, `DESCRIPTION_MAX = 10_000`.
- `domain/ordering.py`: `GAP: Final = 65_536`; `position_between(before: int | None, after: int | None) -> int | None`. Cả hai `None` → 0; thiếu `before` → `after - GAP`; thiếu `after` → `before + GAP`; còn lại `(before + after) // 2`, hết khe (kết quả bằng `before`) → `None`.
- `domain/tasks.py`: `TaskStatus(StrEnum)`: `TODO="todo"`, `DOING="doing"`, `DONE="done"`. `Task` (frozen dataclass): `id, title, description, status, position, due_date: date | None, version: int, created_at, updated_at`.
- `application/paging.py`: `Keyset[K](key: K, id: UUID)`; `type AnyKeyset = Keyset[int] | Keyset[datetime]`; `Page[T](items: tuple[T, ...], next: AnyKeyset | None)`, đều là frozen dataclass generic PEP 695; hàm `to_page[T](rows: Sequence[T], *, limit: int, keyset: Callable[[T], AnyKeyset]) -> Page[T]`, `rows` có tối đa `limit + 1` dòng (dòng thừa chỉ để biết còn trang sau, `next` là keyset của dòng thứ `limit`).
- `application/ports.py`: `Clock = Callable[[], datetime]` và

```python
class TaskRepository(Protocol):
    async def list_column(self, status: TaskStatus, *, limit: int, after: Keyset[int] | None) -> Page[Task]: ...
    async def get(self, task_id: UUID) -> Task: ...                       # TaskNotFound
    async def add_on_top(self, task: NewTask, *, now: datetime) -> Task: ...
    async def update(self, task_id: UUID, changes: TaskChanges, *, expected_version: int, now: datetime) -> Task: ...  # TaskNotFound, VersionConflict
    async def move(self, task_id: UUID, *, to: TaskStatus, after_id: UUID | None, now: datetime) -> Task: ...          # TaskNotFound, AnchorNotInColumn
    async def delete(self, task_id: UUID) -> None: ...                    # TaskNotFound
```

- `application/tasks.py`: `NewTask(title, description, due_date, status)`, `TaskChanges(title, description, due_date)`; use case `CreateTask(tasks, clock)` và `UpdateTask(tasks, clock)`: làm sạch chữ bằng `domain.text` rồi gọi port. Move: router gọi thẳng port, truyền `clock()`.
- `adapters/http/paging.py`: `encode_cursor(keyset: AnyKeyset) -> str` = base64url của `"<key>|<uuid>"`; `decode_cursor[K](raw: str, parse: Callable[[str], K]) -> Keyset[K]`; parser `parse_position` (phải vừa bigint) và `parse_timestamp` (phải có timezone). Mọi lỗi → `InvalidCursor`. `LimitQuery = Annotated[int, Query(ge=1, le=100)]`, `DEFAULT_LIMIT = 50`.

**DB (`0002_tasks`):** bảng `learning.tasks`: `id uuid PK`, `title text`, `description text`, `status text CHECK (status IN ('todo','doing','done'))`, `position bigint`, `due_date date NULL`, `version integer DEFAULT 1`, `created_at`/`updated_at timestamptz`; còn lại NOT NULL. `UNIQUE (status, position) DEFERRABLE INITIALLY IMMEDIATE`, tên `uq_tasks_status_position`. `# WATCH:` phải DEFERRABLE: unique thường kiểm từng dòng, nên `UPDATE` đánh số lại cả cột sẽ đụng chính nó.

**Thuật toán `move` và `add_on_top`** (một transaction):
1. `SELECT pg_advisory_xact_lock(<hằng số TASK_ORDER_LOCK>)`: mọi thay đổi thứ tự xếp hàng. Một người dùng nên một khoá chung là đủ.
2. `after_id` có giá trị: dòng đó phải tồn tại, ở cột `to`, và khác `task_id`; sai → `AnchorNotInColumn`. `before` = vị trí của nó. `after` = vị trí nhỏ nhất lớn hơn `before` trong cột, **bỏ qua chính task đang chuyển**. `after_id` là `None`: `before = None`, `after` = vị trí nhỏ nhất của cột (cũng bỏ qua chính nó).
3. `position_between`; ra `None` thì đánh số lại cả cột bằng một `UPDATE ... FROM (row_number() * GAP)`, rồi lặp lại bước 2 đúng một lần.
4. Ghi `status`, `position`, `updated_at`. **Không** tăng `version`: kéo thẻ không được làm hỏng form đang sửa ở tab khác.

`update` dùng một câu `UPDATE ... WHERE id = :id AND version = :expected RETURNING`; 0 dòng thì kiểm tồn tại để chọn giữa `TaskNotFound` và `VersionConflict`. `# JAVA≈:` `@Version` của JPA.

- [ ] **Bước 1: Viết test unit**

```python
# test_ordering.py (hypothesis)
@given(st.integers(-(2**62), 2**62), st.integers(-(2**62), 2**62))
def test_position_is_strictly_between_or_reports_no_room(a: int, b: int) -> None:
    before, after = sorted((a, b)); assume(before < after)
    result = position_between(before, after)
    assert (result is None and after - before == 1) or (result is not None and before < result < after)
def test_first_last_and_empty_column_positions() -> None:
    assert position_between(None, None) == 0
    assert position_between(None, 10) == 10 - GAP
    assert position_between(10, None) == 10 + GAP

# test_text.py
@pytest.mark.parametrize("raw", ["", "   ", "a\x00b", "a\nb", "\ud800", "x" * 201])
def test_bad_titles_are_rejected(raw: str) -> None: ...
def test_title_is_trimmed_and_normalised() -> None: ...        # "  Ho\u0323c " → "Học"
def test_markdown_keeps_newlines_and_drops_carriage_returns() -> None: ...

# test_paging.py: encode/decode khứ hồi cho int và datetime
@pytest.mark.parametrize("raw", ["", "!!!", "YWJj", <base64 của "99999999999999999999|<uuid>">, <datetime không tz>])
def test_bad_cursor_is_rejected(raw: str) -> None: ...
```

- [ ] **Bước 2: Viết test integration**

```python
# test_tasks_api.py
test_create_then_get_returns_the_same_task
test_new_task_goes_to_the_top_of_its_column
test_put_replaces_fields_and_increments_version          # version 1 → 2, due_date null xoá ngày
test_stale_version_is_409_and_changes_nothing            # slug version-conflict, GET lại còn bản cũ
test_moving_a_card_does_not_invalidate_an_open_edit      # GET version → move → PUT version cũ → 200
test_unknown_task_is_404_for_get_put_move_delete         # parametrize
test_nul_and_blank_titles_are_422_not_500
test_read_scope_cannot_write                              # learning:read gọi POST, PUT, DELETE, move → 403
test_list_pages_through_a_column_without_gaps_or_repeats  # 5 task, limit 2 → 3 trang, next_cursor cuối null
test_limit_out_of_range_is_422                            # 0 và 101

# test_task_ordering.py
test_move_places_the_card_after_the_anchor                # đầu, giữa, cuối, sang cột khác
test_anchor_in_another_column_is_409                      # slug stale-position; task không đổi chỗ
test_moving_after_itself_is_409
test_forty_moves_into_the_same_slot_keep_the_order        # > 16 lần là hết khe → đi qua nhánh đánh số lại
test_concurrent_moves_keep_positions_unique_and_lose_nothing
    # 10 task, gather 10 lần move cùng after_id → mọi response 200; đọc lại đủ 10 id, không trùng
```

  Migration: `current_version == "0002"`; thêm `test_downgrade_to_base_removes_every_table` (sau `downgrade base`, schema `learning` chỉ còn `alembic_version`) và `test_each_revision_goes_down_one_step_and_up_again` (lặp `downgrade -1` / `upgrade +1` qua từng revision). Fixture `engine` thêm `TRUNCATE learning.tasks`.

- [ ] **Bước 3:** `make test s=learning`: đỏ. Code theo thứ tự domain → application → adapters → bootstrap, chạy lại test của từng lớp.
- [ ] **Bước 4: Chạy thật:** build, `make up profile="web learning"`, smoke tạo → move → xoá một task qua gateway. `make check`, `make smoke`.
- [ ] **Bước 5: Commit** `feat(learning): add kanban tasks with stable ordering`.

**Lệnh kiểm tra:** `make test s=learning` (3 lần liên tiếp, vì có test đồng thời), `make check`, `make smoke`.
**Tiêu chí xong:** mọi test trên xanh; migration lên và xuống được; coverage `learning/domain` ≥ 85%; `/v1/ping` không còn trong code.

---

### Task 4: Note (BE)

**Model:** Sonnet. **Mục tiêu:** CRUD note markdown, danh sách không kéo theo thân bài.

**Files:**
- Create: `domain/notes.py`, `application/notes.py`, `adapters/{db,http}/notes.py`, `migrations/versions/0003_notes.py`, `tests/unit/test_notes.py`, `tests/integration/test_notes_api.py`
- Modify: `application/ports.py`, `adapters/db/tables.py`, `domain/{errors,text}.py`, `bootstrap.py`, fixture, test migration (`"0003"`)

**Interfaces:**
- Consumes: `clean_line`, `clean_markdown`, `Page`, `Keyset`, `to_page`, `encode_cursor`, `decode_cursor`, `VersionConflict` (Task 3).
- Produces: `BODY_MAX = 200_000`; `Note(id, title, body, version, created_at, updated_at)`, `NoteSummary` (như trên, không `body`), frozen dataclass.
- Produces: `NoteRepository`: `list_recent(*, limit, after: Keyset[datetime] | None) -> Page[NoteSummary]`, `get(id) -> Note`, `add(title, body, *, now) -> Note`, `update(id, NoteChanges, *, expected_version, now) -> Note`, `delete(id) -> None`. Use case `CreateNote`, `UpdateNote`.
- DB: bảng `learning.notes`, index `ix_notes_updated_at_id` trên `(updated_at DESC, id DESC)`. Danh sách dùng so sánh hàng `(updated_at, id) < (:key, :id)`.

- [ ] **Bước 1: Viết test**

```python
test_create_get_update_delete_round_trip               # body tiếng Việt, emoji, khối code giữ nguyên từng ký tự
test_list_is_newest_edit_first_and_has_no_body
test_notes_edited_at_the_same_instant_page_without_gaps   # chèn 5 dòng cùng updated_at bằng SQL, limit 2
test_stale_version_is_409_and_keeps_the_other_tabs_text
test_body_over_200000_characters_is_422
test_body_with_nul_is_422_not_500
test_unknown_note_is_404_for_get_put_delete
test_script_in_body_is_stored_verbatim                  # BE không lọc HTML; FE chịu trách nhiệm render an toàn
```

- [ ] **Bước 2:** Chạy `make test s=learning`: đỏ. Code. Xanh.
- [ ] **Bước 3:** `make check`, dựng lại image, `make smoke`, gọi thật một vòng CRUD qua gateway bằng `curl` và ghi output.
- [ ] **Bước 4: Commit** `feat(learning): add markdown notes`.

**Lệnh kiểm tra:** `make test s=learning`, `make check`, `make smoke`.
**Tiêu chí xong:** test xanh; `0003` lên và xuống được.

---

### Task 5: Tài liệu và `Storage` (BE)

**Model:** Sonnet. **Mục tiêu:** upload, liệt kê, đổi tên, tải về, xoá file; không nạp cả file vào RAM, không để lại file rác khi lỗi.

**Files:**
- Create: `domain/documents.py`, `application/documents.py`, `adapters/{db,http}/documents.py`, `adapters/storage/{__init__,local}.py`, `migrations/versions/0004_documents.py`, `docs/adr/008-file-storage.md`
- Create: `tests/unit/{test_local_storage,test_documents}.py`, `tests/integration/test_documents_api.py`
- Modify: `settings.py`, `bootstrap.py`, `application/ports.py`, `adapters/db/tables.py`, `problems.py`, `Dockerfile`, `compose.yaml`, `.env.example`, `docs/runbooks/before-going-live.md`

**Interfaces:**
- Produces: `LearningSettings` thêm `files_dir: Path = Path("/data/documents")`, `max_upload_bytes: PositiveInt = 20_971_520`.
- Produces: port

```python
@dataclass(frozen=True, slots=True, kw_only=True)
class StoredFile:
    size_bytes: int
    sha256: str          # hex, tính trong lúc ghi

class Storage(Protocol):
    async def save(self, key: str, chunks: AsyncIterator[bytes], *, max_bytes: int) -> StoredFile: ...  # DocumentTooLarge
    async def open(self, key: str) -> AsyncIterator[bytes]: ...   # StoredFileMissing ngay khi await, trước byte đầu tiên
    async def delete(self, key: str) -> None: ...                 # không có file thì thôi
```

- Produces: `LocalStorage(root: Path)`: constructor kiểm `root` là thư mục ghi được, không thì ném lỗi ngay lúc khởi động. `key` phải khớp `^[0-9a-f]{32}$`, ngược lại `ValueError`. `save` ghi vào `root/.<key>.part`, `fsync`, rồi `os.replace`; mọi lỗi **kể cả `CancelledError`** đều xoá file `.part`. Thao tác file chạy trong `asyncio.to_thread`. `open` đọc khối 64 KiB.
- Produces: `clean_file_name(raw: str) -> str` (`domain/documents.py`): lấy phần sau `/` hoặc `\` cuối cùng, rồi `clean_line(field="name", max_length=255)`; `.` và `..` → `InvalidText`.
- Produces: `Document(id, name, content_type, size_bytes, sha256, created_at)`; storage key là `id.hex`, không bao giờ lấy từ tên file. `content_type` suy từ phần mở rộng bằng `mimetypes.MimeTypes()` (không đọc file của hệ điều hành), không biết thì `application/octet-stream`; **không tin** `Content-Type` client gửi.
- Produces: `DocumentRepository`: `list_recent`, `get`, `add`, `rename(id, name) -> Document`, `delete(id) -> None`. Use case `UploadDocument(documents, storage, clock, max_bytes)`, `DeleteDocument(documents, storage)`, `RenameDocument(documents)`.
- Produces: `content_disposition(name: str) -> str` = `attachment; filename="document"; filename*=UTF-8''<percent-encode>`.
- DB: `learning.documents`, index `(created_at DESC, id DESC)`.

**Quyết định (ghi ADR-008):**
- Body là byte thô đọc bằng `request.stream()`, không multipart. Multipart cần thêm `python-multipart` và chép cả file ra đĩa tạm **trước** khi handler kịp kiểm cỡ. `Content-Length` quá giới hạn thì từ chối ngay; vẫn đếm byte thật vì header có thể sai.
- Upload: ghi file → thêm dòng DB; DB lỗi thì xoá file. Xoá: xoá dòng DB → xoá file; xoá file lỗi thì log `document_file_orphaned` và vẫn 204. Nhờ vậy trường hợp xấu nhất là file mồ côi, không phải dòng DB trỏ vào file không có.
- Không giới hạn loại file: luôn trả `attachment`, gateway đã gửi `nosniff` và CSP `default-src 'none'`, nên HTML hay SVG độc không chạy trong origin của Hub.
- Volume `learning_files` chưa có backup cho tới P6: thêm dòng vào runbook (backup phải gồm cả volume này, không chỉ `pg_dump`).

**Docker:** image tạo `/data/documents` thuộc user `app` **trước** `USER app`. `# WATCH:` named volume chỉ kế thừa chủ sở hữu từ image ở lần tạo đầu. Compose mount `learning_files:/data/documents` cho `learning` (không cho `learning-migrate`).

- [ ] **Bước 1: Viết test**

```python
# test_local_storage.py (tmp_path)
test_saved_bytes_come_back_with_size_and_sha256
test_too_large_stream_raises_and_leaves_no_file         # list(root.iterdir()) == []
test_failure_in_the_middle_leaves_no_file                # generator ném lỗi sau khối đầu
test_cancelled_upload_leaves_no_file
test_key_that_is_not_hex_is_refused                      # "../x", "a/b", ""
test_opening_a_missing_file_fails_before_the_first_byte
test_delete_twice_is_fine
test_unwritable_root_fails_at_startup                    # root là file thường, không phải thư mục

# test_documents.py
@pytest.mark.parametrize(("raw", "clean"), [
    ("../../etc/passwd", "passwd"), ("C:\\tmp\\a.pdf", "a.pdf"), ("Báo cáo.pdf", "Báo cáo.pdf"),
])
def test_file_name_keeps_only_the_last_part(raw, clean) -> None: ...
def test_database_failure_removes_the_stored_file() -> None: ...
def test_storage_failure_on_delete_is_logged_not_raised() -> None: ...

# test_documents_api.py
test_upload_then_download_returns_identical_bytes        # 300 KiB ngẫu nhiên, nhiều hơn một khối
test_download_is_an_attachment_with_the_vietnamese_name  # filename*=UTF-8''B%C3%A1o%20c%C3%A1o.pdf
test_quotes_and_crlf_in_name_cannot_inject_headers       # CRLF → 422; dấu " tải về được, header vẫn một dòng
test_declared_length_over_limit_is_413                   # app với max_upload_bytes=10
test_stream_longer_than_limit_without_content_length_is_413
test_empty_upload_is_422
test_html_file_is_still_an_attachment
test_rename_changes_only_the_name
test_delete_removes_row_and_file
test_missing_file_on_disk_is_500_stored_file_missing     # problem+json, không lộ đường dẫn
test_read_scope_cannot_upload_rename_or_delete
test_list_is_newest_first_and_pages
```

- [ ] **Bước 2:** `make test s=learning`: đỏ. Code. Xanh.
- [ ] **Bước 3: Chạy thật qua gateway:** upload một file ~15 MiB, tải về, so `sha256sum`; file 21 MiB → ghi lại chính xác những gì `curl` nhận được (có thể là 413 hoặc kết nối bị đóng, vì server trả lời trước khi đọc hết body); trong lúc upload xem `docker stats`: RAM của `learning` không tăng theo cỡ file. Sau đó `make down`, `make up profile="web learning"`: file vẫn tải được.
- [ ] **Bước 4:** Map `starlette.requests.ClientDisconnect` sang 400 `client-disconnected` để ngắt giữa chừng không thành log `unhandled_error`. Kiểm bằng `curl --limit-rate` rồi Ctrl-C: không còn file `.part`.
- [ ] **Bước 5: Commit** `feat(learning): store uploaded documents on a volume`.

**Lệnh kiểm tra:** `make test s=learning`, `make check`, `make smoke`, các phép thử ở Bước 3 và 4.
**Tiêu chí xong:** byte tải về giống hệt; không có file rác trong mọi ca lỗi; dữ liệu còn sau `down`/`up`; số RAM đo được ghi vào `progress.md`.

---

### Task 6: FE 1: menu con và bảng kanban

**Model:** Sonnet (skill `frontend-design` cho phần nhìn). **Mục tiêu:** dùng được kanban trong Hub bằng chuột và bàn phím.

**Files:**
- Create: `web/src/modules/learning/{index.ts,api.ts,ordering.ts,KanbanPage.tsx,TaskPage.tsx}`, `web/tests/learning/{ordering.test.ts,KanbanPage.test.tsx,TaskPage.test.tsx}`
- Modify: `web/src/hub/registry/Menu.tsx`, `web/tests/{Menu.test.tsx,helpers.tsx,modules.test.ts}`, `web/src/styles.css`, `web/package.json` (`npm install -w web @hello-pangea/dnd`)

**Interfaces:**
- `Menu`: service `available` có từ 2 mục menu trở lên thì dưới link tiêu đề có `<ul>` các link con theo `menu[].label`. Service 1 mục hoặc `unavailable`: giữ nguyên như hiện tại. Đây là thay đổi chung của shell, không nhắc tên `learning`.
- `api.ts`: kiểu `Task`, `TaskStatus`, `Page<T> = { items: T[]; next_cursor: string | null }`; `apiJson<T>(path, init?)`; các hàm `listTasks(status, cursor)`, `createTask`, `getTask`, `updateTask`, `moveTask(id, {status, after_id})`, `deleteTask`. Tất cả đi qua `apiFetch`.
- `ordering.ts`: `afterIdAt(column: Task[], index: number, draggedId: string): string | null`: bỏ thẻ đang kéo khỏi cột, trả id của phần tử `index - 1`, hoặc `null` nếu `index` là 0.
- Route: `/learning/tasks`, `/learning/tasks/$taskId`. Query key: `["learning", "tasks", status]`, `["learning", "task", id]`.

**Hành vi:**
- Ba cột "Cần làm", "Đang làm", "Xong"; mỗi cột một `useInfiniteQuery`, nút "Tải thêm" khi còn `next_cursor`. Ô thêm nhanh ở cột "Cần làm" (Enter để thêm). Thẻ có tiêu đề (link tới trang sửa), hạn, và tay cầm kéo `aria-label="Di chuyển <tiêu đề>"`. Task quá hạn (trước hôm nay theo giờ máy, chưa "Xong") có chữ "Quá hạn", không chỉ đổi màu.
- Thả thẻ: cập nhật cache ngay, gọi `moveTask`; lỗi thì tải lại cả cột nguồn và đích, hiện `role="alert"` "Không chuyển được, đã tải lại bảng."
- Trang sửa: form tiêu đề, mô tả, hạn. 409 `version-conflict`: giữ nguyên chữ đang gõ, hiện "Task đã được sửa ở nơi khác." và nút "Xem bản mới" (bấm mới thay nội dung form). Xoá hỏi bằng `window.confirm`.
- 403 `insufficient-scope`: hiện "Tài khoản chưa có quyền, hãy đăng nhập lại." (token cũ chưa có scope mới).

- [ ] **Bước 1: Viết test** (msw), chạy `npm run test -w web`, dán dòng FAIL:

```ts
// ordering.test.ts
test("dropping first in a column has no anchor", ...);                 // null
test("moving down inside a column skips the dragged card", ...);       // [a,b,c], kéo a tới index 2 → "c"
test("dropping into another column anchors on the card above", ...);
// Menu.test.tsx
test("service with several pages shows them as sub-links", ...);       // Kanban, Ghi chú, Tài liệu
test("service with one page has no sub-list", ...);
// KanbanPage.test.tsx
test("shows each task in its column", ...);
test("adding a task clears the box and shows the card on top", ...);
test("load more appends the next page", ...);
test("overdue task is labelled in text, done task is not", ...);
test("failed move reloads the board and says so", ...);                // gọi handler onDragEnd đã export, không giả lập kéo trong jsdom
// TaskPage.test.tsx
test("save sends the version that was loaded", ...);
test("conflict keeps what I typed and offers the new version", ...);
test("delete asks first", ...);                                        // confirm trả false → không gọi API
test("missing scope tells me to log in again", ...);
```

- [ ] **Bước 2: Code**, xanh. `modules.test.ts` kiểm có `learning`.
- [ ] **Bước 3: Xem thật:** `make web-dev` (hoặc dựng lại image `web`), thử kéo bằng chuột và bằng phím (Tab tới tay cầm, Space, mũi tên, Space). Không mở được trình duyệt thì ghi rõ, để e2e Task 8 làm.
- [ ] **Bước 4: Commit** `feat(web): add the learning kanban board`.

**Lệnh kiểm tra:** `make web-check`, `make check`.
**Tiêu chí xong:** test xanh, coverage FE ≥ 70%; có dòng đỏ trong `progress.md`; test menu cũ không đổi vẫn xanh.

---

### Task 7: FE 2: note và tài liệu

**Model:** Sonnet. **Mục tiêu:** viết note markdown có xem trước an toàn; upload và tải tài liệu.

**Files:**
- Create: `web/src/modules/learning/{NotesPage,NotePage,DocumentsPage}.tsx`, `web/tests/learning/{NotesPage,NotePage,DocumentsPage}.test.tsx`
- Modify: `index.ts`, `api.ts`, `styles.css`, `web/package.json` (`react-markdown`, `remark-gfm`)

**Interfaces:**
- Route `/learning/notes`, `/learning/notes/new`, `/learning/notes/$noteId`, `/learning/documents`.
- `api.ts` thêm: `listNotes`, `getNote`, `createNote`, `updateNote`, `deleteNote`, `listDocuments`, `uploadDocument(file: File)` (body là `File`, `Content-Type: application/octet-stream`, tên qua `encodeURIComponent`), `renameDocument`, `deleteDocument`, `downloadDocument(doc): Promise<void>` (`apiFetch` → blob → `URL.createObjectURL` → thẻ `<a download>`, rồi revoke). `# LEARN:` không dùng link thẳng vì access token chỉ ở bộ nhớ, trình duyệt không tự gắn header được.
- `MAX_UPLOAD_BYTES = 20 * 1024 * 1024` ở `api.ts`, kiểm trước khi gửi.

**Hành vi:**
- `NotePage`: textarea và khung xem trước cạnh nhau. Render bằng `react-markdown` + `remark-gfm`, **không** thêm `rehype-raw`. Link có `rel="noreferrer"` và mở tab mới. Nút Lưu; có thay đổi chưa lưu thì rời trang phải hỏi (`useBlocker` của TanStack Router, gồm cả `beforeunload`). 409: như `TaskPage`.
- `DocumentsPage`: chọn file, bảng tên, cỡ (KB/MB), ngày, nút Tải về, Đổi tên, Xoá. Đang gửi thì nút bị khoá và hiện "Đang tải lên…". File quá cỡ hoặc rỗng: báo lỗi, không gọi API.

- [ ] **Bước 1: Viết test**, dán dòng FAIL:

```ts
test("markdown preview renders headings, tables and code", ...);
test("raw html and javascript links in a note do nothing", ...);    // "<img src=x onerror=...>" → không có <img>; [x](javascript:...) → href không chứa javascript:
test("leaving with unsaved text asks, after saving it does not", ...);
test("conflict keeps my text and offers the other version", ...);
test("notes list shows titles and loads more", ...);
test("upload sends the raw file with its encoded name", ...);       // "Báo cáo #1.pdf"
test("file over 20 MiB is refused before any request", ...);        // File giả có size đè bằng defineProperty
test("server error during upload is shown and the button works again", ...);
test("download asks the api with the token and uses the document name", ...);
```

- [ ] **Bước 2: Code**, xanh.
- [ ] **Bước 3:** Ghi cỡ bundle trước và sau (output của `npm run build -w web`). JS chính tăng quá 150 KB gzip thì tách `NotePage` bằng `lazyRouteComponent`.
- [ ] **Bước 4: Commit** `feat(web): add notes and documents pages`.

**Lệnh kiểm tra:** `make web-check`, `make check`.
**Tiêu chí xong:** test xanh; test HTML độc đỏ khi thêm tạm `rehype-raw` (thử thật nếu package đã có trong lockfile; không có thì ghi là chưa thử, không cài thêm chỉ để thử).

---

### Task 8: Smoke G2, e2e, CI

**Model:** Sonnet. **Mục tiêu:** chứng minh trên stack thật rằng `learning` sống khi `core` chết, và ba tính năng chạy từ trình duyệt, ở máy lẫn CI.

**Files:**
- Create: `services/learning/tests/smoke/test_learning_survives_core.py`, `web/e2e/learning.spec.ts`
- Modify: `web/e2e/support.ts`, `.github/workflows/ci.yml` (nếu còn thiếu), `docs/learn/p2.md`

**Interfaces:**
- Consumes: `login`, `loggedIn`, `menuItem` của `support.ts`; mọi route và nhãn ở Task 6, 7.
- Dữ liệu e2e dùng tiêu đề duy nhất `e2e-<Date.now()>-<tên>` và tự xoá cuối test, vì DB dev không bị dọn.

- [ ] **Bước 1: Viết smoke G2** (`finally` luôn `docker compose ... up -d --wait core`, timeout 120 s):

```python
async def test_learning_serves_valid_tokens_while_core_is_down(gateway) -> None:
    # login → GET /api/learning/v1/tasks?status=todo 200 (nạp cache JWKS) → compose stop core
    # → cùng token GET lại: 200; POST rồi DELETE một task: 201, 204
    # → GET /api/core/v1/me: 502 hoặc 504 (chứng minh core chết thật)
async def test_learning_restarted_while_core_is_down_says_503_not_401(gateway) -> None:
    # stop core → restart learning, chờ healthy → GET: 503, slug auth-keys-unavailable
    # → start core, chờ healthy → thử lại tối đa 10 s: 200
```

- [ ] **Bước 2: Viết e2e**

```ts
test("kanban: add, move with the keyboard, survives reload", ...);
  // thêm thẻ → focus "Di chuyển <tiêu đề>" → Space, ArrowRight, Space → chờ response POST .../move 200
  // → reload → thẻ ở cột "Đang làm" → xoá
test("note: save markdown, hostile html stays inert", ...);
  // body có "<img src=x onerror=\"window.__pwned=1\">" → window.__pwned là undefined, <strong> của markdown hiện đúng
test("two tabs editing one note: the second save is told, not lost", ...);
test("document: upload then download gives the same bytes", ...);
  // so Buffer của download với file gốc, tên "Báo cáo e2e.pdf"
```

- [ ] **Bước 3: Thấy đỏ thật:** tạm bỏ nhánh stale-if-error bằng cách cho `ttl_seconds=0` và xoá `_keys` khi refresh lỗi → smoke G2 đỏ; hoàn tác. Ghi dòng đỏ.
- [ ] **Bước 4:** `make e2e-up`, `make seed-dev-user`, `make smoke`, `make e2e` hai lần liên tiếp. Chú ý rate limit `/auth` (helper `login` đã chờ `Retry-After`).
- [ ] **Bước 5: Commit** `test(learning): cover core outage and the learning pages end to end`. Hỏi Khánh rồi push, mở PR nháp, đợi CI xanh, ghi thời gian job.

**Lệnh kiểm tra:** `make check`, `make smoke`, `make e2e`, `gh pr checks`.
**Tiêu chí xong:** xanh ở máy hai lần và ở CI; job ≤ 25 phút.

---

### Task 9: Skill thêm service và tổng kết P2

**Model:** Sonnet viết; Opus review qua `reviewer`. **Mục tiêu:** P4 thêm `trading` không phải dò lại các chỗ cần sửa; đóng phase đúng quy định.

**Files:**
- Create: `.claude/skills/new-service/SKILL.md`, `.claude/skills/new-endpoint/SKILL.md` (cả hai `disable-model-invocation: true`)
- Modify: `tools/hub_tools/tests/unit/test_harness.py` (`test_expected_skills_exist` thêm hai tên), `docs/learn/{p2,harness}.md`, `docs/adr/004-shared-postgres.md`, `docs/progress.md`, `docs/plan-p2.md`

- [ ] **Bước 1: `/new-service <tên>`**: danh sách việc theo thứ tự, lấy từ `notes/p2/task-02-*.md` và đối chiếu `git show --stat <commit Task 2>`: mỗi file trong commit đó phải có mặt trong skill hoặc có lý do bỏ. Có nhắc: lần thứ 3 chép khung (P4) thì rút phần chung (health, `env.py`, fixture) theo §10.6. `/new-endpoint`: test → domain → port → adapter → router → problem → fixture `TRUNCATE` → migration, mỗi bước trỏ tới file mẫu của `learning`.
- [ ] **Bước 2: Thử thật** bằng `claude -p`: "/new-service trading, chỉ liệt kê file sẽ tạo và sửa, không ghi gì". So với danh sách ở Bước 1, thiếu thì sửa skill. Ghi kết quả vào `harness.md`.
- [ ] **Bước 3: `learn/p2.md` hoàn chỉnh:** sơ đồ request có `learning` và JWKS; 5–10 đoạn code quan trọng (`file:dòng`, rà bằng `grep -n`): optimistic lock, thứ tự có khe, unique deferrable, keyset pagination, ghi file atomic, streaming, stale-if-error, kéo thả lạc quan; mỗi khái niệm mới so với Java; lỗi thường gặp; thứ tự nên đọc.
- [ ] **Bước 4: Đo:** `docker stats --no-stream` khi rảnh và sau e2e (đầu vào chọn VPS ở P6); số connection thật từ `pg_stat_activity` theo role, ghi vào ADR-004.
- [ ] **Bước 5: Review:** `mkdir -p .claude/tmp`, `git diff main...HEAD > .claude/tmp/review.diff`, gọi `reviewer`, tập trung: Review Focus 1–5, upload và tải file, quyền scope từng endpoint, transaction của `move`. Sửa mục "chặn merge" (test đỏ trước). Sau đó `/code-review`.
- [ ] **Bước 6:** Chạy `/phase-close`. Commit `docs: close out P2`. Hỏi Khánh trước khi push; CI xanh; Khánh merge.

**Lệnh kiểm tra:** `make check`, `make smoke`, `make e2e`, `gh pr checks`.
**Tiêu chí xong:** bảng nghiệm thu dưới đây được tick, có bằng chứng trong `progress.md`.

---

## Nghiệm thu P2 (đối chiếu spec §9)

- [ ] CRUD của task, note, tài liệu có test integration với Postgres thật (Task 3, 4, 5).
- [ ] Migration lên và xuống chạy được, từng revision và cả chuỗi (Task 3, 4, 5).
- [ ] G2: `core` chết, `learning` vẫn phục vụ token còn hạn (Task 8).
- [ ] G1: thêm service không sửa code của `core`; shell web chỉ đổi phần menu con dùng chung (Task 2, 6).
- [ ] Phân trang `limit`/`cursor` và lỗi RFC 9457 trên mọi endpoint (§12.1).
- [ ] File đi qua interface `Storage` (§12.2).
- [ ] `CLAUDE.md` cho `core` và `learning`; bốn skill của dự án (§11.6).
- [ ] Backoff đăng nhập không còn check-then-act (Task 0).
- [ ] CI xanh; `docs/learn/p2.md` và `docs/notes/p2/` đủ cho mọi task.

## Chỗ spec mâu thuẫn hoặc còn mơ hồ cho P2

Khánh nói "làm theo đề xuất hợp lý" ngày 19/12/2026. Các đề xuất dưới đây có hiệu lực khi Khánh duyệt plan; spec chưa bị sửa. Bốn mục đầu là mâu thuẫn hoặc khoảng trống thật trong spec.

| # | Chỗ mơ hồ | Đề xuất |
|---|---|---|
| 1 | §3.4 mức 2 đòi service kiểm quyền trên dữ liệu trong DB, nhưng §1 loại đa người dùng, và worker P3 dùng service token nên `sub` không phải Khánh. | Không có cột owner, chỉ kiểm scope. Cần thì thêm cột bằng migration (expand). |
| 2 | §4 và §9 ghi "tài liệu" mà không định nghĩa; §12.2 nói file upload đi qua `Storage`. | Tài liệu = file upload, ≤ 20 MiB, mọi loại, luôn tải về dạng attachment. Không có link web. |
| 3 | §4 ghi learning "sau đó RAG", §9 chỉ có "RAG nâng cao" sau P8; RAG cơ bản không thuộc phase nào. | Ngoài P2, gom vào sau P8. P2 cũng không có tìm kiếm. |
| 4 | §0.2 và §3.3 nói thêm service chỉ cần registry và thư mục FE; thực tế cần cả route Traefik, Compose, scope (ADR-002 chọn file provider tĩnh). | Hiểu "không sửa logic lõi" là không sửa code `core` và shell. Phần còn lại là khai báo, gom vào `/new-service`. |
| 5 | §4 ghi learning có worker từ P3. | P2 không có worker, không có Temporal. |
| 6 | Cột kanban cố định hay tự tạo. | Ba cột cố định `todo`, `doing`, `done`. |
| 7 | Task gồm những gì. | Tiêu đề, mô tả markdown, hạn tuỳ chọn (workflow "kế hoạch buổi sáng" ở P3 cần). Không nhãn, không ưu tiên. |
| 8 | Xoá mềm hay xoá hẳn. | Xoá hẳn, FE hỏi lại. ⚠️ Backup tới P6 mới có, nên trước đó dữ liệu trong Hub chỉ có một bản trên máy. |
| 9 | §8 "chỉ bật service đang làm". | `learning` ở profile `learning`. Không bật thì menu báo `unavailable`, đúng thiết kế. |
| 10 | §11.6 xếp `/new-service`, `/new-endpoint`, `/phase-close` vào P1–P2, và §10.6 nói có skill `code-conventions`; P1 chưa làm cái nào. | Làm trong P2: hai cái đầu ở Task 9 (sau khi đã làm thật một lần), hai cái sau ở Task 1. |
| 11 | §11.6 hook nhắc cập nhật `progress.md` (P1–P3). | Để P3: chưa có lần nào quên được ghi nhận trong `progress.md`. |
| 12 | Service chưa có khoá JWKS thì trả gì (spec chỉ nói cache). | 503, không phải 401, vì 401 làm SPA xoá phiên. |
