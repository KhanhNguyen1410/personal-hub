# P3 Engine + Telegram Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: dùng `superpowers:executing-plans` để làm từng task (không dùng subagent-driven, vì spec §11.7b yêu cầu code ở phiên chính). Mỗi task một phiên. Các bước dùng checkbox (`- [ ]`).

> Trạng thái: lập 21/12/2026. 4 câu hỏi chặn đã được Khánh chốt theo đề xuất; các điểm còn lại ở bảng "Quyết định đã chốt" cuối file. Chưa bắt đầu code.

**Goal:** Temporal chạy thật trong stack. Workflow dài có bước duyệt bởi con người: duyệt từ Hub hoặc Telegram, chỉ một lần thành công, hết hạn thì từ chối. Service gọi nhau bằng service token (client credentials). Workflow thật đầu tiên là "kế hoạch buổi sáng" của `learning`.

**Architecture:** Temporal Server tự host, lưu trên Postgres chung (DB và role riêng). `core` giữ `ApprovalRequest`, `notifications` và endpoint `auth/token`; chỉ `core` gửi signal. Signal chỉ để **đánh thức**, trạng thái thật nằm trong bảng `core.approvals` (quyết định #9). `telegram-bot` là service thứ ba: giữ bot token, nhận tin bằng long polling, gọi API duyệt của `core` bằng service token. Logic chờ duyệt dùng chung nằm ở `hub_common.temporal.approval`; worker của `learning` chạy workflow buổi sáng theo Schedule.

**Tech Stack:** như P2. Thêm: `temporalio` 1.38.0 (wheel `cp311-abi3`, chạy được trên 3.15), `aiogram` 3.34.0 (đòi `pydantic<2.15`, `aiohttp<3.15`; repo đang ở pydantic 2.14.4), image `temporalio/server:1.33.0`, `temporalio/admin-tools:1.33.0`, `temporalio/ui:2.61.0`. Kiểm trên PyPI và Docker Hub ngày 21/12/2026.

**Spec:** `docs/spec.md` v1.7: §2 (3, 4), §3.4 (service ↔ service, Notifier, test P3), §4 (core, telegram-bot), §4.2, §4.4, §5.1, §8, §9 (P3), §10, §11.6–11.7, §12.1–12.2.

## Global Constraints

- Mọi ràng buộc ở "Global Constraints" của `plan-p0.md`, `plan-p1.md`, `plan-p2.md` vẫn áp dụng.
- Workflow deterministic: không I/O, không `datetime.now()`, không `random`, không `uuid4()` trong workflow; dùng `workflow.now()`, `workflow.uuid4()`. Mọi I/O nằm trong activity (§5.1).
- **Mỗi activity khai báo `RetryPolicy` rõ ràng** bằng hằng số ở `hub_common.temporal.retry` (§5.1). Không gọi `execute_activity` mà thiếu `retry_policy=` (có test kiểm bằng AST ở Task 2).
- Workflow ID có nghĩa: `<service>.<workflow>.<khoá nghiệp vụ>`, ví dụ `learning.morning-plan` (Schedule tự thêm hậu tố thời gian) hoặc `learning.morning-plan.manual-<UTC>`. Task queue: `<service>`, ví dụ `learning`.
- Đổi logic workflow đã chạy thì bọc bằng `workflow.patched("<id>")` và thêm history mới vào thư mục replay; **không** sửa history cũ.
- Worker **không bao giờ** cầm token người dùng; chỉ dùng `ServiceTokenProvider` (§3.4).
- Chỉ `core` gửi signal `approval_decided` (§2.4, §4.4). `telegram-bot` và worker không có quyền tạo Temporal client gửi signal tới workflow của service khác.
- `core` phải khởi động và phục vụ login khi Temporal hoặc `telegram-bot` chết (G2): kết nối Temporal là lười, có timeout, lỗi không làm hỏng `/health/ready`.
- Notifier là best-effort: lỗi gửi Telegram được log và đếm, **không** làm hỏng request gọi nó (login, refresh, quyết định duyệt).
- Scope mới: `approval:create`, `approval:read`, `approval:decide`, `notify:send`, `telegram:send`. Dev user có thêm `approval:read`, `approval:decide`.
- Múi giờ nghiệp vụ: `Asia/Ho_Chi_Minh` (hằng số `BUSINESS_TZ` ở `hub_common.temporal.time`); mọi `datetime` lưu và truyền vẫn là UTC.
- Thêm dependency chỉ với package ghi trong plan này; package khác thì hỏi Khánh.
- **Push và merge: hỏi Khánh trước mỗi lần** (khác P2). Nhánh `p3-engine`, mỗi task một commit.
- `.claude/settings.json` có thể bị auto mode chặn sửa: khi đó ghi đúng đoạn JSON vào `docs/notes/p3/` và nhờ Khánh dán.

## Review Focus

Năm tình huống spec ngầm đòi hỏi mà dễ hỏng nhất. Mỗi dòng có test ở task sở hữu nó.

1. **Signal mất sau khi quyết định đã commit** (Temporal chết đúng lúc, worker đang tắt): workflow vẫn ra đúng kết quả theo DB khi tỉnh lại hoặc khi tới hạn, không treo mãi và không tự đổi thành "từ chối" một yêu cầu đã duyệt. Task 5, 7.
2. **Quyết định và hết hạn trùng thời điểm**: đúng một bên thắng ở DB; workflow theo bên thắng. Task 5 (SQL), Task 7 (workflow).
3. **Callback Telegram cũ, lặp hoặc giả** (bấm lại tin nhắn hôm qua, `callback_data` sửa tay, `chat_id` lạ): 409 được hiện thành "đã xử lý", dữ liệu lạ bị bỏ qua, không bao giờ 500. Task 6.
4. **Service token hết hạn giữa chừng hoặc `core` khởi động lại** (khoá đổi): provider lấy token mới một lần rồi thử lại, không lặp vô hạn, không gọi `auth/token` dồn dập. Task 3.
5. **Temporal hoặc `core` chết lúc Schedule tới giờ**: lần chạy bị lỡ chạy bù trong cửa sổ catchup 1 giờ, không chạy hai lần cùng ngày (`overlap=SKIP`, catchup < 24 h). Task 7.

## Quy trình mở và đóng mỗi task

Giống P2, với `docs/learn/p3.md` (viết trong lúc làm) và `docs/notes/p3/task-NN-<tên>.md`. Thêm:

- Test workflow chạy bằng `WorkflowEnvironment.start_time_skipping()`; lần đầu SDK tải test server về máy (cần mạng). Ghi thời gian chạy vào `progress.md`.
- Gọi `verifier` ở cuối Task 2, 5, 7, 9.
- Task 5 và 10 đánh dấu thêm `# JAVA≈:` cho chỗ so được với Spring (`@Transactional`, Spring Security OAuth2 client).

**Nhánh:** `p3-engine` tách từ `main` (`cbdc610`). Một PR, merge một lần cuối phase bằng merge commit, **sau khi Khánh đồng ý**.

## Tổng quan task

| # | Task | Model | Phụ thuộc |
|---|---|---|---|
| 0 | Harness P3: hook nhắc `progress.md`; sửa smoke chập chờn | Sonnet | – |
| 1 | Rút phần chung vì có service thứ 3 | Sonnet | 0 |
| 2 | Temporal trong Compose, `hub_common.temporal`, đo connection | Sonnet (Opus nếu fail 2 lần) | 1 |
| 3 | Client credentials (`core`) và `ServiceTokenProvider` | Sonnet (Opus nếu fail 2 lần) | 1 |
| 4 | Notifications ở `core` và `FanoutNotifier` | Sonnet | 3 |
| 5 | `ApprovalRequest`, API duyệt, signal | **Opus** | 2, 4 |
| 6 | Service `telegram-bot` | Sonnet | 3, 5 |
| 7 | `ApprovalGate`, worker `learning`, workflow buổi sáng, replay, skill test Temporal | **Opus** thiết kế bước 1–3, Sonnet phần còn lại | 2, 5 |
| 8 | FE: trang Duyệt, chuông thông báo | Sonnet | 5 |
| 9 | Nghiệm thu: `engine-smoke`, e2e, CI, đo RAM | Sonnet | 6, 7, 8 |
| 10 | Review bảo mật (`reviewer`, Opus), ADR, `learn/p3.md`, đóng phase | Sonnet viết, **Opus** review | 9 |

## Cấu trúc file sau P3 (phần mới)

```
libs/hub_common/src/hub_common/
  auth/service_token.py          # ServiceClientSettings, ServiceTokenProvider, ServiceTokenAuth
  web/health.py                  # health_router(checks) — rút từ core/learning
  temporal/__init__.py settings.py client.py retry.py time.py worker.py approval.py
  testing/temporal.py            # fixture time-skipping, replay_directory()
services/core/src/core/
  domain/{clients,approvals,notifications}.py
  application/{client_credentials,approvals,notifications}.py
  adapters/db/{service_clients,approvals,notifications}.py
  adapters/http/{token,approvals,notifications}.py
  adapters/notify/{db,telegram,fanout}.py
  adapters/temporal/signals.py   # TemporalApprovalSignaler
  migrations/versions/000N_{service_clients,notifications,approvals}.py
services/telegram_bot/            # package `telegram_bot`, dist `hub-telegram-bot`
  src/telegram_bot/domain/callbacks.py
  src/telegram_bot/application/{ports,decide}.py
  src/telegram_bot/adapters/{http/messages.py,core_api.py,telegram/{bot,messenger}.py}
  src/telegram_bot/{settings,bootstrap,__main__}.py
services/learning/src/learning/
  domain/planning.py
  application/morning_plan.py
  adapters/temporal/{workflows,activities,worker,schedule,cli}.py
  tests/workflow/{test_morning_plan.py,test_replay.py,histories/}
deploy/docker/service.Dockerfile  # một Dockerfile, ARG SERVICE
deploy/compose/temporal/{dynamicconfig.yaml,setup-schema.sh}
web/src/hub/approvals/  web/src/hub/shell/NotificationBell.tsx
.claude/skills/temporal-testing/SKILL.md
docs/adr/{009-temporal,010-service-tokens,011-telegram,012-approval-truth}.md
```

## Hợp đồng API mới

`core` (tiền tố `/v1`; lỗi RFC 9457 `urn:hub:problem:<slug>`):

| Method, path | Scope | Thành công | Lỗi |
|---|---|---|---|
| `POST /auth/token` (form, **chỉ nội bộ**, không có route ở gateway) | – (client secret) | 200 `{access_token, token_type:"Bearer", expires_in:900, scope}` | 401 `invalid-client`; 400 `invalid-scope`, `unsupported-grant-type`. Body thêm `error` theo RFC 6749 §5.2 |
| `POST /approvals` | `approval:create` | 201 `Approval`; trùng `idempotency_key` thì 200 bản cũ | 422 |
| `GET /approvals?status=&limit=&cursor=` | `approval:read` | 200 trang `Approval`, mới nhất trước | – |
| `GET /approvals/{id}` | `approval:read` | 200 | 404 `approval-not-found` |
| `POST /approvals/{id}/decision` `{decision:"approve"\|"reject"}` | `approval:decide` | 200 `Approval` | 404; 409 `approval-already-decided`, 409 `approval-expired` |
| `POST /approvals/{id}/expire` | `approval:create` | 200 `Approval` (trạng thái cuối, kể cả khi bên quyết định đã thắng) | 404 |
| `POST /notifications` | `notify:send` | 202 | 422 |
| `GET /notifications?unread=&limit=&cursor=` | `hub:read` | 200 trang `Notification`, kèm header `X-Unread-Count` | – |
| `POST /notifications/{id}/read` | `hub:read` | 204 | 404 `notification-not-found` |

`Approval`: `{id, kind, title, details: object, status: "pending"|"approved"|"rejected"|"expired", workflow_id, created_at, expires_at, decided_at, decided_via: "hub"|"telegram"|null}`. `ttl_seconds` khi tạo: 30 đến 86 400.

`telegram-bot`: `POST /v1/messages` (scope `telegram:send`) `{text, approval_id?: uuid}` → 202; có `approval_id` thì gắn hai nút Duyệt/Từ chối. 502 `telegram-unavailable` khi Bot API lỗi.

---

### Task 0: Harness P3 và sửa smoke chập chờn

**Model:** Sonnet. **Mục tiêu:** hook nhắc cập nhật `progress.md` (việc dời từ P2, quyết định P2 #11); `make smoke` xanh ổn định.

**Files:**
- Create: `tools/hub_tools/src/hub_tools/hooks/progress_reminder.py`, `tools/hub_tools/tests/unit/test_progress_reminder.py`
- Modify: `.claude/settings.json` (hook `Stop`), `deploy/traefik/dynamic/*.yaml` (serversTransport), `services/learning/tests/smoke/test_learning_survives_core.py` (nếu bước 1 chứng minh test sai)

**Interfaces:**
- Produces: `python -m hub_tools.hooks.progress_reminder`: đọc `git status --porcelain`; nếu có file đổi dưới `services/`, `libs/`, `web/`, `deploy/`, `infra/` mà `docs/progress.md` không đổi thì in JSON `{"systemMessage": "Chưa cập nhật docs/progress.md cho thay đổi này"}` và exit 0. Không chặn (không `decision: block`). Lỗi git thì im lặng exit 0.

- [ ] **Bước 1: Tìm nguyên nhân smoke chập chờn** (dùng `superpowers:systematic-debugging`). Triệu chứng ngày 21/12: `test_learning_serves_valid_tokens_while_core_is_down` 1 pass / 1 fail; `GET /api/core/v1/me` khi `core` đã stop bị `httpx.ReadTimeout` sau 5 s thay vì 502/504. Giả thuyết đầu: Traefik giữ kết nối hoặc chờ dial tới IP cũ (mặc định `dialTimeout` 30 s). Chạy test 10 lần, ghi tỉ lệ fail vào `progress.md`.
- [ ] **Bước 2: Test hook trước**

```python
def test_reminds_when_code_changed_but_progress_did_not(tmp_git_repo) -> None: ...
def test_silent_when_progress_changed_too(tmp_git_repo) -> None: ...
def test_silent_when_only_docs_changed(tmp_git_repo) -> None: ...
def test_silent_when_git_fails(tmp_path) -> None: ...   # không phải repo → không in gì, exit 0
```
- [ ] **Bước 3: Code** hook; nếu nguyên nhân đúng giả thuyết: `serversTransport` mặc định `forwardingTimeouts.dialTimeout: 2s`. Đổi test smoke chỉ khi bước 1 chứng minh test sai, ghi lý do.
- [ ] **Bước 4: Chạy thật:** `make smoke` 5 lần liên tiếp xanh; trong phiên Claude sửa một file ở `services/` rồi kết thúc lượt: thấy nhắc.
- [ ] **Bước 5: Commit** `chore(harness): remind to update progress and fix the flaky core-down smoke`.

**Lệnh kiểm tra:** `make test s=hub_tools`, `make smoke` ×5.
**Tiêu chí xong:** 5/5 smoke xanh; hook có test; `learn/harness.md` thêm mục P3 (hook này, vì sao).

---

### Task 1: Rút phần chung vì có service thứ 3

**Model:** Sonnet. **Mục tiêu:** `telegram-bot` là lần lặp thứ 3 của khung service (§10.6 rule of three). Chỉ rút cái **đã lặp 3 lần** khi tính cả bot: health router và Dockerfile. Phần DB (`env.py` Alembic, fixture Postgres) bot không có, nên vẫn copy tới P4.

**Files:**
- Create: `libs/hub_common/src/hub_common/web/health.py`, `libs/hub_common/tests/unit/test_health.py`, `deploy/docker/service.Dockerfile`
- Modify: `services/{core,learning}/src/*/adapters/http/health.py` (xoá, dùng chung), `bootstrap.py` hai service, `deploy/compose/compose.yaml` (`build.dockerfile` + `args.SERVICE`), xoá `services/{core,learning}/Dockerfile`, `.claude/skills/new-service/SKILL.md`, `services/learning/CLAUDE.md` (dòng "đừng trừu tượng hoá trước P4": sửa thành chỉ phần DB)

**Interfaces:**
- Produces: `type ReadinessCheck = Callable[[], Awaitable[None]]`; `def health_router(*, checks: Mapping[str, ReadinessCheck], timeout_seconds: float) -> APIRouter` với `GET /health/live` → 200 `{"status":"ok"}`, `GET /health/ready` → 200 hoặc 503 `{"status": "...", "checks": {name: "ok"|"fail"}}`. Check vượt timeout tính là fail. Hành vi giữ y như `core/adapters/http/health.py` hiện tại (hai file đang giống hệt nhau trừ tên).
- Produces: `deploy/docker/service.Dockerfile` với `ARG SERVICE` (`core`, `learning`, `telegram_bot`), chép `pyproject.toml` của **mọi** thành viên workspace bằng một `COPY` dùng glob, `uv sync --locked --package hub-${SERVICE}`; `CMD` do Compose truyền.

- [ ] **Bước 1: Test:** chuyển test health hiện có của hai service sang `hub_common/tests/unit/test_health.py` (live 200; ready 200 khi mọi check ok; 503 khi một check ném lỗi; 503 khi một check chậm hơn timeout). Chạy: FAIL vì chưa có module.
- [ ] **Bước 2: Code**, xoá bản copy, sửa `bootstrap.py`.
- [ ] **Bước 3: Chạy thật:** `make check`, `make build`, `make up profile="web learning"`, `make smoke`.
- [ ] **Bước 4: Commit** `refactor: share the health router and one service Dockerfile`.

**Tiêu chí xong:** không còn hai bản `health.py`; image build từ một Dockerfile; smoke xanh; `/new-service` trỏ tới Dockerfile chung.

---

### Task 2: Temporal trong Compose và `hub_common.temporal`

**Model:** Sonnet (Opus nếu fail 2 lần). **Mục tiêu:** Temporal Server chạy local trên Postgres chung; thư viện kết nối, retry, worker dùng chung; ngân sách connection đo lại (ADR-004).

**Files:**
- Create: `deploy/compose/temporal/{dynamicconfig.yaml,setup-schema.sh}`, `libs/hub_common/src/hub_common/temporal/{__init__,settings,client,retry,time,worker}.py`, `libs/hub_common/src/hub_common/testing/temporal.py`, `libs/hub_common/tests/unit/{test_temporal_settings,test_retry_policies}.py`, `libs/hub_common/tests/workflow/test_worker_runs.py`, `tools/hub_tools/tests/unit/test_activity_retry_lint.py`, `docs/adr/009-temporal.md`
- Modify: `deploy/compose/compose.yaml`, `deploy/compose/postgres/provision-db.sh`, `.env.example`, `Makefile` (`engine-ui` in hướng dẫn SSH tunnel không cần ở local; thêm help cho profile `engine`), `pyproject.toml`/`uv.lock` (`uv add temporalio==1.38.0` vào `hub-common`), `docs/adr/004-shared-postgres.md`, `docs/adr/005-versions.md`

**Cấu hình (giá trị chính xác):**
- Postgres: `provision-db.sh` tạo role `temporal` (mật khẩu `HUB_DB_PASSWORD_TEMPORAL`) và hai database `temporal`, `temporal_visibility` do role này làm chủ. Chạy lại được.
- `temporal-schema` (image `temporalio/admin-tools:1.33.0`, profile `engine`, `restart: "no"`): chạy `setup-schema.sh`: `temporal-sql-tool ... setup-schema -v 0.0` rồi `update-schema -d <thư mục schema postgres12>` cho cả hai DB; sau đó đợi server và `temporal operator namespace create --retention 7d hub` (bỏ qua nếu đã có). **Không** dùng image `auto-setup`.
- `temporal` (image `temporalio/server:1.33.0`, profile `engine`, `mem_limit: 384m`): persistence Postgres (`postgres12`), `NUM_HISTORY_SHARDS=4`, max connection mỗi store: default 10, visibility 5. Không publish cổng; nội bộ `temporal:7233`. **Bước đầu của task:** đọc `config_template.yaml` trong image đúng version để lấy đúng tên biến môi trường, ghi vào `notes/p3/task-02-*.md`.
- `temporal-ui` (`temporalio/ui:2.61.0`, profile `engine`, `mem_limit: 128m`): publish `127.0.0.1:8233:8080` chỉ ở dev (prod dùng SSH tunnel, §3.1).
- `# WATCH:` `NUM_HISTORY_SHARDS` không đổi được sau khi đã tạo cluster; đổi phải `make db-reset`.
- Env chung cho worker: `HUB_TEMPORAL_ADDRESS=temporal:7233`, `HUB_TEMPORAL_NAMESPACE=hub`.

**Interfaces:**
- Produces: `TemporalSettings(BaseSettings)` prefix `HUB_TEMPORAL_`, frozen: `address: str`, `namespace: str = "hub"`, `connect_timeout_seconds: PositiveFloat = 5`.
- Produces: `async def connect(settings: TemporalSettings) -> temporalio.client.Client` (bọc `asyncio.timeout`; lỗi → `TemporalUnavailable(Exception)`).
- Produces: `hub_common.temporal.retry`: `NO_RETRY = RetryPolicy(maximum_attempts=1)`; `HTTP_CALL = RetryPolicy(initial_interval=1s, backoff_coefficient=2, maximum_interval=30s, maximum_attempts=5, non_retryable_error_types=["PermanentActivityError"])`; `DB_WRITE = RetryPolicy(initial_interval=1s, backoff_coefficient=2, maximum_interval=10s, maximum_attempts=3)`. Lớp `PermanentActivityError(Exception)` cho lỗi 4xx không nên thử lại.
- Produces: `hub_common.temporal.time`: `BUSINESS_TZ: Final = ZoneInfo("Asia/Ho_Chi_Minh")`; `def business_date(moment: datetime) -> date`.
- Produces: `async def run_worker(client: Client, *, task_queue: str, workflows: Sequence[type], activities: Sequence[Callable[..., Any]]) -> None`: chạy tới khi nhận SIGTERM/SIGINT rồi `worker.shutdown()` có `graceful_shutdown_timeout=10s`.
- Produces (test): `hub_common.testing.temporal`: fixture `time_skipping_env` (scope session), `async def replay_directory(path: Path, workflows: Sequence[type]) -> int` (trả số history đã replay; 0 history thì fail).
- Produces (lint): test `test_activity_retry_lint.py` quét AST mọi file `adapters/temporal/workflows.py` dưới `services/` và `libs/`, fail nếu một lời gọi `workflow.execute_activity*` thiếu keyword `retry_policy`.

- [ ] **Bước 1: Test** (FAIL trước):

```python
def test_settings_read_hub_temporal_prefix(monkeypatch) -> None: ...
def test_no_retry_allows_exactly_one_attempt() -> None: ...            # NO_RETRY.maximum_attempts == 1
def test_http_call_does_not_retry_permanent_errors() -> None: ...
def test_business_date_uses_ho_chi_minh() -> None: ...                  # 2026-12-21T17:30Z → 2026-12-22
async def test_connect_times_out_when_server_is_missing() -> None: ...  # address 127.0.0.1:1 → TemporalUnavailable
async def test_worker_executes_a_trivial_workflow(time_skipping_env) -> None: ...
def test_execute_activity_without_retry_policy_is_reported(tmp_path) -> None: ...
```
- [ ] **Bước 2: Code** thư viện, Compose, provision.
- [ ] **Bước 3: Chạy thật:** `make db-provision`, `make up profile="web learning engine"`; `docker compose ... exec temporal-ui wget -qO- http://temporal:7233` không cần; thay vào đó `docker compose ... run --rm temporal-schema temporal operator namespace describe hub` thấy namespace; mở `http://127.0.0.1:8233`. Dừng hẳn rồi `up` lại lần hai: schema job chạy lại không lỗi.
- [ ] **Bước 4: Đo:** `pg_stat_activity` nhóm theo `usename` khi stack rảnh và sau 5 phút; `docker stats --no-stream` cho `temporal`, `temporal-ui`. Ghi vào ADR-004 (bảng "Số đo P3") và `learn/harness.md`. Ngân sách Temporal dự trù 40: nếu đo > 30 thì hạ max connection và ghi lý do.
- [ ] **Bước 5: Docs:** ADR-009 (tự host vs Temporal Cloud; `auto-setup` vs job schema; shard 4; Postgres chung; vì sao không publish 7233); ADR-005 thêm version. Commit `feat(engine): run Temporal on the shared Postgres with a shared client library`.

**Lệnh kiểm tra:** `make check`, `make up profile="web learning engine"`, `make smoke`.
**Tiêu chí xong:** namespace `hub` có; UI mở được; dừng/bật lại không mất namespace; connection và RAM đã đo, nằm trong §8 (Temporal server + UI ≤ 512 MB).

---

### Task 3: Client credentials và `ServiceTokenProvider`

**Model:** Sonnet (Opus nếu fail 2 lần). **Mục tiêu:** worker và bot lấy service token với scope hẹp (§3.4). Test bắt buộc P3: "client credentials đúng scope".

**Files:**
- Create: `services/core/src/core/{domain/clients.py,application/client_credentials.py,adapters/db/service_clients.py,adapters/http/token.py}`, `migrations/versions/000N_service_clients.py`, `libs/hub_common/src/hub_common/auth/service_token.py`; test tương ứng ở `services/core/tests/{unit,integration}/`, `libs/hub_common/tests/unit/test_service_token.py`
- Modify: `core/adapters/cli.py` (lệnh `create-client`), `core/adapters/keys/issuer.py`, `core/bootstrap.py`, `core/adapters/http/problems.py`, `hub_common/auth/__init__.py`, `Makefile` (`seed-service-clients`), `hub_tools/env_file.py` (sinh secret), `.env.example`, `deploy/traefik/dynamic/routes.yaml` (chặn `/api/core/v1/auth/token`)

**Interfaces:**
- Produces (domain): `@dataclass(frozen=True, slots=True, kw_only=True) class ServiceClient: client_id: str; secret_hash: str; allowed_scopes: frozenset[str]; disabled: bool`. `def grant_scopes(client: ServiceClient, requested: frozenset[str] | None) -> frozenset[str]`: `None` → toàn bộ `allowed_scopes`; có scope ngoài `allowed_scopes` → `ScopeNotAllowed(CoreError)`.
- Produces (application): `class IssueServiceToken` với `async def __call__(self, *, client_id: str, client_secret: str, scope: str | None) -> IssuedAccessToken`. Client không tồn tại, bị tắt hoặc sai secret → cùng một lỗi `InvalidClient` (không lộ client nào tồn tại); vẫn chạy verify argon2 với hash giả khi client không tồn tại (thời gian phản hồi như nhau). Lỗi được ghi audit `service_token_denied` và gọi Notifier severity `warning`.
- Produces (issuer): `RsaAccessTokenIssuer.issue_service(client_id: str, scopes: frozenset[str]) -> IssuedAccessToken`: `sub = "client:<client_id>"`, `aud = "hub-api"`, TTL 15 phút, cùng `kid`.
- Produces: bảng `core.service_clients(client_id text pk, secret_hash text not null, allowed_scopes text[] not null, disabled_at timestamptz null, created_at timestamptz not null)`.
- Produces (CLI): `python -m core.adapters.cli create-client --client-id <id> --secret-env <VAR> --scope <s>...` (tạo hoặc cập nhật). `make seed-service-clients` tạo: `learning-worker` (`approval:create approval:read notify:send`), `telegram-bot` (`approval:read approval:decide`).
- Produces (`hub_common.auth.service_token`):
  - `ServiceClientSettings(BaseSettings)` prefix `HUB_SERVICE_CLIENT_`: `token_url: str`, `client_id: str`, `client_secret: SecretStr`, `scopes: tuple[str, ...] = ()`, `timeout_seconds: PositiveFloat = 5`, `refresh_margin: float = 0.2` (làm mới khi còn < 20% TTL).
  - `class ServiceTokenProvider`: `__init__(self, http: httpx.AsyncClient, settings: ServiceClientSettings, *, clock: Callable[[], datetime] = utc_now)`; `async def token(self) -> str` (cache; một `asyncio.Lock` để 50 coroutine đồng thời chỉ gây 1 request); `def invalidate(self) -> None`. Lỗi mạng hoặc 5xx → `ServiceTokenUnavailable(AuthError)`; 400/401 → `ServiceTokenRejected(AuthError)` (không thử lại).
  - `class ServiceTokenAuth(httpx.Auth)`: gắn `Authorization: Bearer`; gặp 401 thì `invalidate()` và gửi lại **đúng một lần**.
- `core` tự ký token cho chính nó khi gọi bot (`issue_service("core", {"telegram:send"})`), không đi qua HTTP (quyết định #6).

- [ ] **Bước 1: Test** (FAIL trước):

```python
# core unit
def test_requested_scope_outside_allowed_is_rejected() -> None: ...
def test_no_requested_scope_grants_all_allowed() -> None: ...
# core integration (Postgres thật)
async def test_client_credentials_returns_token_with_requested_scope(api) -> None: ...   # verify_token → scopes == {"approval:read"}
async def test_wrong_secret_is_401_invalid_client(api) -> None: ...
async def test_unknown_client_is_401_same_body_as_wrong_secret(api) -> None: ...
async def test_disabled_client_is_401(api) -> None: ...
async def test_scope_not_allowed_is_400_invalid_scope(api) -> None: ...
async def test_password_grant_is_400_unsupported_grant_type(api) -> None: ...
async def test_service_token_sub_is_client_prefixed(api) -> None: ...                     # sub == "client:telegram-bot"
async def test_service_token_cannot_call_user_only_endpoint(api) -> None: ...             # /v1/me → 403
# hub_common
async def test_provider_caches_token_until_refresh_margin(fake_core) -> None: ...
async def test_concurrent_callers_trigger_one_token_request(fake_core) -> None: ...      # gather 50 → 1 POST
async def test_auth_retries_once_after_401_with_new_token(fake_core) -> None: ...
async def test_auth_gives_up_after_second_401(fake_core) -> None: ...                     # trả 401, tổng 2 request
async def test_rejected_credentials_raise_without_retry(fake_core) -> None: ...
# smoke
async def test_token_endpoint_is_not_routed_by_gateway(gateway) -> None: ...              # 404
```

  `fake_core` dùng `httpx.MockTransport`.
- [ ] **Bước 2: Code** domain → application → adapter → router → CLI → Makefile.
- [ ] **Bước 3: Chạy thật:** `make setup` (sinh secret mới vào `.env` nếu thiếu), `make seed-service-clients`, từ container `learning` gọi `http://core:8000/v1/auth/token` bằng `curl`, giải mã token thấy đúng `sub` và `scope`.
- [ ] **Bước 4: Docs:** ADR-010 (client_secret_post, endpoint chỉ nội bộ, `core` tự ký cho mình, không có refresh token cho service). `learn/p3.md` mục "service token". Commit `feat(core): issue service tokens with client credentials`.

**Tiêu chí xong:** mọi test trên xanh; secret không nằm trong log (`grep` log `core` sau smoke).

---

### Task 4: Notifications ở `core` và `FanoutNotifier`

**Model:** Sonnet. **Mục tiêu:** thông báo có một bản trong DB (cho Hub) và một bản gửi qua bot; Notifier của P1 (IP lạ, refresh dùng lại) từ nay tới Telegram.

**Files:**
- Create: `core/{domain/notifications.py,application/notifications.py,adapters/db/notifications.py,adapters/http/notifications.py,adapters/notify/{db,telegram,fanout}.py}`, migration `000N_notifications.py`, test tương ứng
- Modify: `core/bootstrap.py`, `core/settings.py` (`telegram_url: str | None = None`, `notify_timeout_seconds: PositiveFloat = 3`), `.env.example`

**Interfaces:**
- Consumes: `Notifier` Protocol hiện có (`core/application/ports.py:85`), không đổi chữ ký.
- Produces: bảng `core.notifications(id uuid pk, event text, severity text, title text, body text, details jsonb, approval_id uuid null, created_at timestamptz, read_at timestamptz null)`, index `(read_at, created_at desc)`.
- Produces: `DbNotifier`, `TelegramNotifier(http: httpx.AsyncClient, url: str, token: Callable[[], str])` (POST `/v1/messages`, timeout `notify_timeout_seconds`), `FanoutNotifier(notifiers: Sequence[Notifier])`: gọi lần lượt; một notifier ném lỗi thì log `notify_failed` + đếm metric, gọi tiếp cái sau, **không** ném ra ngoài. `telegram_url` là `None` → không có `TelegramNotifier`.
- Produces: `Notifier.notify` có thể nhận `details["approval_id"]`; `TelegramNotifier` chuyển nó thành trường `approval_id` của bot. Tiêu đề và nội dung tiếng Việt do `application/notifications.py` dựng theo `event` (bảng một chỗ, hằng số).
- Produces: endpoint `POST/GET /v1/notifications`, `POST /v1/notifications/{id}/read` theo bảng hợp đồng.

- [ ] **Bước 1: Test:**

```python
async def test_fanout_keeps_going_when_telegram_fails() -> None: ...          # DB vẫn có bản ghi, không ném
async def test_login_succeeds_when_telegram_is_down(api) -> None: ...          # bot URL trỏ tới cổng chết
async def test_worker_notification_is_listed_unread(api) -> None: ...          # POST bằng token notify:send → GET unread
async def test_unread_count_header_counts_only_unread(api) -> None: ...
async def test_mark_read_twice_is_still_204(api) -> None: ...
async def test_user_token_cannot_post_notifications(api) -> None: ...          # 403
async def test_reused_refresh_token_creates_critical_notification(api) -> None: ...
```
- [ ] **Bước 2: Code**, migration lên/xuống có trong `test_migrations.py`.
- [ ] **Bước 3: Chạy thật:** `make up`, đăng nhập Hub, gọi `GET /api/core/v1/notifications` thấy thông báo đăng nhập (nếu IP lạ) hoặc tạo bằng token worker.
- [ ] **Bước 4: Commit** `feat(core): store notifications and fan them out to Telegram`.

**Tiêu chí xong:** login không chậm thêm quá `notify_timeout_seconds` khi bot chết; test xanh.

---

### Task 5: `ApprovalRequest`, API duyệt, signal

**Model:** Opus. **Mục tiêu:** luồng §4.4 ở phía `core`: tạo, liệt kê, quyết định nguyên tử, hết hạn nguyên tử, signal. Test bắt buộc P3: "duyệt đồng thời (Hub và Telegram) chỉ một lần thành công".

**Files:**
- Create: `core/{domain/approvals.py,application/approvals.py,adapters/db/approvals.py,adapters/http/approvals.py,adapters/temporal/signals.py}`, migration `000N_approvals.py`, test unit/integration, `docs/adr/012-approval-truth.md`
- Modify: `core/application/ports.py` (`ApprovalRepository`, `ApprovalSignaler`), `core/bootstrap.py`, `core/settings.py`, `core/adapters/http/problems.py`, compose (`core` có `HUB_TEMPORAL_*`, **không** `depends_on: temporal`), `Makefile` (`seed-dev-user` thêm `approval:read approval:decide`)

**Interfaces:**
- Produces (domain): `class ApprovalStatus(StrEnum)`: `PENDING`, `APPROVED`, `REJECTED`, `EXPIRED`. `class DecisionChannel(StrEnum)`: `HUB`, `TELEGRAM`. `@dataclass(frozen=True, slots=True, kw_only=True) class Approval` với đủ trường trong "Hợp đồng API" + `idempotency_key: str`. `def channel_for(subject: str) -> DecisionChannel`: `"client:telegram-bot"` → `TELEGRAM`; `sub` là UUID người dùng → `HUB`; còn lại → `DecisionNotAllowed(CoreError)`. Kênh lấy từ token, **không** từ body.
- Produces (port): `ApprovalRepository` gồm `add(new: NewApproval, *, now) -> tuple[Approval, bool]` (bool = mới tạo; trùng `idempotency_key` trả bản cũ), `get(id)`, `list(status, limit, after)`, `decide(id, status, channel, *, now) -> Approval | None` (đúng câu `UPDATE ... WHERE id=:id AND status='pending' AND expires_at > :now RETURNING *`; `None` = 0 dòng), `expire(id, *, now) -> Approval` (`UPDATE ... SET status='expired' WHERE id=:id AND status='pending' RETURNING *`; 0 dòng → đọc lại và trả trạng thái hiện có).
- Produces (port): `ApprovalSignaler.wake(workflow_id: str, approval_id: uuid.UUID) -> None`. Adapter `TemporalApprovalSignaler`: kết nối lười, signal `approval_decided` với payload `str(approval_id)`, timeout 3 s, thử 3 lần (0,2 s, 0,4 s); hết lượt thì log `approval_signal_failed` (error) và đếm metric, **không** ném.
- Produces (use case): `DecideApproval.__call__(*, approval_id, decision, subject) -> Approval`: `decide()` trong transaction cùng dòng audit (`approval_decided`: ai, kênh, lúc nào) → commit → `wake()`. 0 dòng → đọc lại: `EXPIRED` hoặc `expires_at <= now` → `ApprovalExpired`; còn lại → `ApprovalAlreadyDecided`. `CreateApproval` sau khi commit gọi Notifier (event `approval_requested`, `details.approval_id`).
- `# LEARN:` signal chỉ đánh thức; workflow đọc kết quả từ DB (quyết định #9, ADR-012).

- [ ] **Bước 1: Test:**

```python
# unit
def test_channel_is_telegram_for_bot_client() -> None: ...
def test_channel_is_hub_for_user_subject() -> None: ...
def test_other_clients_cannot_decide() -> None: ...                              # client:learning-worker → DecisionNotAllowed
# integration (Postgres thật)
async def test_create_is_idempotent_on_key(api) -> None: ...                     # 201 rồi 200, cùng id
async def test_ttl_outside_bounds_is_422(api) -> None: ...                       # 29 và 86401
async def test_concurrent_hub_and_telegram_decisions_only_one_wins(api) -> None: ...
    # 20 vòng: gather(POST approve bằng token user, POST reject bằng token client:telegram-bot)
    # → đúng một 200 và một 409 approval-already-decided; DB đúng 1 dòng audit approval_decided
async def test_decision_after_expiry_is_409_expired(api, frozen_clock) -> None: ...
async def test_expire_after_decision_returns_the_decision(api) -> None: ...      # status approved, không đổi
async def test_concurrent_decide_and_expire_one_wins(api) -> None: ...           # 20 vòng, trạng thái cuối khớp bên trả thành công
async def test_decision_records_channel_from_token_not_body(api) -> None: ...
async def test_signal_failure_still_returns_200(api, failing_signaler) -> None: ...
async def test_core_starts_and_logs_in_when_temporal_is_down(api_without_temporal) -> None: ...
async def test_scopes_are_enforced(api) -> None: ...                             # thiếu approval:decide → 403
```
- [ ] **Bước 2: Code** theo thứ tự `/new-endpoint`: domain → port → adapter → router → problem → migration.
- [ ] **Bước 3: Chạy thật:** `make up profile="web learning engine"`, tạo approval bằng token `learning-worker`, duyệt bằng token dev user qua gateway, gọi lại → 409. Dừng `temporal` rồi duyệt một approval khác: 200, log có `approval_signal_failed`.
- [ ] **Bước 4: Docs:** ADR-012 (DB là sự thật, signal là đánh thức; vì sao commit rồi mới signal; phương án đã loại: signal trong transaction, outbox). `learn/p3.md` sơ đồ §4.4 thật. Commit `feat(core): add approval requests with atomic decisions`.

**Lệnh kiểm tra:** `make test s=core`, `make smoke`. Gọi `verifier`.
**Tiêu chí xong:** test đồng thời xanh 20/20 vòng, chạy 3 lần liên tiếp; Temporal chết không làm `core` chết.

---

### Task 6: Service `telegram-bot`

**Model:** Sonnet. **Mục tiêu:** gửi thông báo và yêu cầu duyệt có nút; bấm nút gọi API duyệt của `core`. Test bắt buộc P3: "Telegram từ `chat_id` lạ bị từ chối".

**Trước khi bắt đầu, Khánh làm:** tạo bot bằng BotFather, ghi `HUB_TELEGRAM_BOT_TOKEN` và `HUB_TELEGRAM_CHAT_ID` vào `.env` (Claude không đọc `.env`). Thiếu thì làm hết phần có fake, để smoke thật lại cuối task.

**Files:**
- Create: `services/telegram_bot/` theo `/new-service` (không DB, không migration, không manifest, không mục menu): `CLAUDE.md`, `pyproject.toml` (`uv add aiogram==3.34.0` vào package này), `src/telegram_bot/{settings,bootstrap,__main__}.py`, `domain/{callbacks,errors}.py`, `application/{ports,decide}.py`, `adapters/{core_api.py,http/messages.py,telegram/{bot,messenger}.py}`; test `tests/{unit,integration,smoke}/`, `docs/adr/011-telegram.md`
- Modify: `pyproject.toml`, `uv.lock`, `.importlinter` (layers + `services-are-independent` thêm `telegram_bot`), compose (`telegram-bot`, profile `telegram`, `mem_limit: 128m`, không publish cổng), `core` env `HUB_CORE_TELEGRAM_URL=http://telegram-bot:8000`, `.env.example`, `Makefile` (`telegram-smoke`)

**Interfaces:**
- Produces (domain): `class Verdict(StrEnum)`: `APPROVE = "a"`, `REJECT = "r"`. `def encode_callback(approval_id: uuid.UUID, verdict: Verdict) -> str` → `"ap:<32 hex>:<a|r>"` (≤ 64 byte, giới hạn của Telegram); `def decode_callback(data: str) -> tuple[uuid.UUID, Verdict]`, dữ liệu sai dạng → `MalformedCallback`.
- Produces (port): `ApprovalApi.decide(approval_id, verdict) -> DecisionResult` với `class DecisionResult(StrEnum)`: `APPLIED`, `ALREADY_DECIDED`, `EXPIRED`, `NOT_FOUND`; `Messenger.send(text: str, *, approval_id: uuid.UUID | None) -> None`.
- Produces (use case): `HandleDecisionCallback.__call__(*, chat_id: int, data: str) -> str` trả câu hiển thị (bảng một chỗ): `chat_id` khác `settings.chat_id` → log `telegram_foreign_chat` (warning, đếm metric), trả `""` và **không** gọi `core`; `MalformedCallback` → "Nút không hợp lệ"; còn lại theo `DecisionResult`.
- Produces (adapter): `CoreApprovalApi(http: httpx.AsyncClient)` với `ServiceTokenAuth`, `HUB_TELEGRAM_CORE_URL=http://core:8000`; map 200/409-slug/404 sang `DecisionResult`; 5xx hoặc timeout → `CoreUnavailable`, hiện "Hệ thống bận, thử lại".
- Produces (adapter aiogram): `Router` chỉ có handler `callback_query` (prefix `ap:`) và `message` (`/start` trả "Đang hoạt động" cho đúng chat). Mọi update từ chat khác bị bỏ qua sau khi log. Handler mỏng: gọi use case, `answer_callback_query`, sửa tin nhắn gốc (bỏ nút, thêm dòng kết quả).
- Produces: process duy nhất: FastAPI (`/health/live`, `/health/ready`, `POST /v1/messages`) và `Dispatcher.start_polling` chạy trong cùng lifespan bằng `asyncio.TaskGroup`; polling chết thì `/health/ready` trả 503.
- `HUB_TELEGRAM_*`: `bot_token: SecretStr`, `chat_id: int`, `core_url`, `polling_timeout_seconds: PositiveInt = 30`; `HUB_SERVICE_CLIENT_*` cho client `telegram-bot`.

- [ ] **Bước 1: Test:**

```python
def test_callback_round_trips_and_fits_64_bytes() -> None: ...         # hypothesis trên uuid
def test_malformed_callback_is_rejected() -> None: ...                 # "ap:xyz:a", "ap:<hex>:x", ""
async def test_foreign_chat_is_ignored_and_core_not_called() -> None: ...
async def test_already_decided_is_shown_not_raised() -> None: ...
async def test_expired_is_shown() -> None: ...
async def test_core_down_shows_retry_message() -> None: ...
async def test_messages_endpoint_requires_telegram_send_scope(api) -> None: ...   # token notify:send → 403
async def test_message_with_approval_has_two_buttons(api, fake_bot_api) -> None: ...
async def test_ready_is_503_when_polling_stopped(api) -> None: ...
```

  `fake_bot_api`: server `aiohttp.test_utils` giả Bot API, bot tạo với `TelegramAPIServer.from_base(<url fake>)`; ghi lại request để assert `reply_markup`.
- [ ] **Bước 2: Code** theo `/new-service`; ghi vào `notes/p3/task-06-*.md` chỗ `/new-service` không khớp với service không có DB, và sửa skill.
- [ ] **Bước 3: Chạy thật (smoke thủ công):** `make up profile="web learning engine telegram"`; `make telegram-smoke` tạo một approval TTL 120 s → tin nhắn có nút tới Telegram của Khánh → Khánh bấm Duyệt → tin nhắn đổi thành "Đã duyệt"; bấm lại nút còn sót ở tin nhắn cũ (gửi lần 2) → "Đã xử lý trước đó". Ghi kết quả vào `progress.md`.
- [ ] **Bước 4: Docs:** ADR-011 (aiogram vs python-telegram-bot: PTB 22.8 đòi `httpx<0.29`, repo đang 0.29; long polling vì local không có URL public, webhook xét lại ở P6; chỉ bot giữ token). `# WATCH:` aiogram chặn `pydantic<2.15`. Commit `feat(telegram-bot): send approval requests and relay decisions to core`.

**Tiêu chí xong:** test xanh; smoke thật với Telegram đã chạy và có bằng chứng (hoặc ghi rõ đang chờ token của Khánh).

---

### Task 7: `ApprovalGate`, worker `learning`, workflow buổi sáng

**Model:** Opus thiết kế bước 1–3 (workflow, gate, replay), Sonnet phần còn lại. **Mục tiêu:** workflow thật có bước duyệt, chạy theo Schedule; có test time-skipping và replay; skill viết test Temporal.

**Hành vi workflow (đã chốt):** 07:00 `Asia/Ho_Chi_Minh` mỗi ngày. Đọc task `learning` chưa `done` có `due_date` ≤ hôm nay. Gửi tóm tắt (đến hạn hôm nay, quá hạn). Có task quá hạn → yêu cầu duyệt "Dời N task quá hạn sang hôm nay", TTL 2 giờ. Duyệt → đặt `due_date = hôm nay` cho các task **vẫn còn** quá hạn và chưa `done` lúc áp dụng; từ chối hoặc hết hạn → gửi "Giữ nguyên hạn". Không có task nào → gửi "Hôm nay không có task đến hạn".

**Files:**
- Create: `libs/hub_common/src/hub_common/temporal/approval.py` + test workflow; `services/learning/src/learning/{domain/planning.py,application/morning_plan.py,adapters/temporal/{workflows,activities,worker,schedule,cli}.py}`; `services/learning/tests/{unit/test_planning.py,integration/test_reschedule.py,workflow/{conftest,test_morning_plan,test_replay}.py,workflow/histories/morning_plan_v1_*.json}`; `tools/hub_tools/src/hub_tools/temporal_history.py`; `.claude/skills/temporal-testing/SKILL.md`
- Modify: `learning/application/ports.py` (`TaskRepository.list_due`, `reschedule`), `learning/adapters/db/tasks.py`, `learning/bootstrap.py` (thêm `build_worker_dependencies`), compose (`learning-worker`: profile `engine`, cùng image, `command: ["python", "-m", "learning.adapters.temporal.worker"]`, `mem_limit: 128m`, `depends_on: learning-migrate`, `HUB_SERVICE_CLIENT_*` cho `learning-worker`), `Makefile` (`morning-plan`, `temporal-history`), `services/learning/CLAUDE.md`

**Interfaces:**
- Produces (`hub_common.temporal.approval`, dùng lại ở P4):
  - `@dataclass(frozen=True, slots=True, kw_only=True) class ApprovalSpec: kind: str; title: str; details: dict[str, str]; ttl: timedelta`.
  - `class ApprovalOutcome(StrEnum)`: `APPROVED`, `REJECTED`, `EXPIRED`.
  - `async def request_approval(spec: ApprovalSpec) -> ApprovalOutcome` (gọi **trong workflow**): đăng ký signal handler `approval_decided` bằng `workflow.set_signal_handler`; activity `create_approval` (`idempotency_key = f"{workflow_id}:{run_id}:{kind}:{workflow.uuid4()}"` sinh trong workflow, `HTTP_CALL`); rồi lặp: `workflow.wait_condition(lambda: woken, timeout=còn lại tới expires_at)`; bị đánh thức → activity `read_approval` (`HTTP_CALL`); `pending` (commit chưa thấy) → chờ tiếp; tới hạn → activity `expire_approval` (`HTTP_CALL`) và theo trạng thái nó trả (bên quyết định có thể đã thắng).
  - Activities ở `hub_common.temporal.approval.ApprovalActivities(http: httpx.AsyncClient)` (client đã gắn `ServiceTokenAuth`): `create_approval`, `read_approval`, `expire_approval`, `send_notification`. 4xx → `PermanentActivityError`.
- Produces (domain `planning.py`): `@dataclass(frozen=True, slots=True, kw_only=True) class MorningPlan: today: date; due_today: tuple[TaskRef, ...]; overdue: tuple[TaskRef, ...]`; `def build_morning_plan(tasks: Sequence[TaskRef], today: date) -> MorningPlan`; `def summary_text(plan: MorningPlan) -> str`; `def reschedule_title(count: int) -> str`.
- Produces (port): `TaskRepository.list_due(*, on_or_before: date) -> list[TaskRef]` (không lấy `done`); `reschedule(task_ids: Sequence[uuid.UUID], *, to: date, now: datetime) -> int` (chỉ đổi dòng còn `due_date < to` và chưa `done`; tăng `version`; trả số dòng).
- Produces (workflow): `MorningPlanWorkflow.run(self) -> MorningPlanResult` (`{date, notified, approval: ApprovalOutcome | None, rescheduled: int}`), task queue `learning`. Ngày lấy bằng `business_date(workflow.now())`, không nhận tham số.
- Produces (schedule): `async def ensure_morning_schedule(client: Client) -> None`: tạo hoặc cập nhật schedule ID `learning.morning-plan`, cron `0 7 * * *`, `time_zone_name="Asia/Ho_Chi_Minh"`, `overlap=ScheduleOverlapPolicy.SKIP`, `catchup_window=timedelta(hours=1)`. Worker gọi lúc khởi động. Action dùng workflow ID `learning.morning-plan` (Temporal tự thêm hậu tố thời gian). `overlap=SKIP` + catchup 1 h đủ để không chạy hai lần trong một ngày; `# WATCH:` đổi catchup lên ≥ 24 h thì phá điều này. Test: `test_schedule_spec_is_7am_ho_chi_minh_skip_overlap` đọc `describe()` sau `ensure_morning_schedule` (time-skipping env), và gọi hai lần không lỗi.
- Produces (CLI): `make morning-plan` = `python -m learning.adapters.temporal.cli run-now`: start workflow ID `learning.morning-plan.manual-<UTC timestamp>` và in ID.
- Produces (tool): `make temporal-history wf=<workflow_id> out=<path>` (`hub_tools.temporal_history`): tải history JSON của một workflow đã chạy xong từ Temporal thật.

- [ ] **Bước 1: Test workflow** (time-skipping, activity giả đăng ký cùng tên):

```python
async def test_no_due_tasks_sends_one_message_and_no_approval(env) -> None: ...
async def test_overdue_tasks_request_approval_with_two_hour_ttl(env) -> None: ...
async def test_approved_reschedules_overdue_tasks(env) -> None: ...
async def test_no_decision_expires_and_keeps_dates(env) -> None: ...                    # tua 2h → EXPIRED, rescheduled == 0
async def test_decision_wins_over_expiry_when_signal_was_lost(env) -> None: ...         # không signal; expire_approval trả APPROVED → reschedule chạy
async def test_wake_up_before_commit_keeps_waiting(env) -> None: ...                    # read_approval trả pending lần 1, approved lần 2
async def test_duplicate_signal_does_not_reschedule_twice(env) -> None: ...
async def test_activity_failure_retries_per_policy(env) -> None: ...                    # send_notification lỗi 2 lần rồi ok
```
- [ ] **Bước 2: Test thường:** `test_planning.py` (ranh giới ngày: task hạn hôm qua là quá hạn, hôm nay là đến hạn, `done` không tính); `test_reschedule.py` (Postgres thật: task được đánh dấu `done` giữa lúc duyệt và lúc áp dụng thì không đổi; trả đúng số dòng).
- [ ] **Bước 3: Code** gate → domain → port/adapter → activities → workflow → worker → schedule → CLI.
- [ ] **Bước 4: Replay:** chạy thật `make morning-plan` hai lần (một lần duyệt qua Hub API, một lần để hết hạn với TTL rút ngắn bằng `HUB_LEARNING_MORNING_APPROVAL_TTL_SECONDS=60`), `make temporal-history` lưu vào `tests/workflow/histories/morning_plan_v1_{approved,expired}.json`; `test_replay.py` gọi `replay_directory(...) == 2`. Sửa thử thứ tự một activity trong workflow → replay FAIL (dán dòng lỗi vào `progress.md`), rồi hoàn lại.
- [ ] **Bước 5: Skill** `.claude/skills/temporal-testing/SKILL.md`: khi nào time-skipping, khi nào replay, cách giả activity cùng tên, cách thu history, `workflow.patched`, các lỗi đã gặp trong task này (§11.6). Có test cấu trúc skill trong `test_harness.py` như các skill P2.
- [ ] **Bước 6: Commit** `feat(learning): plan the morning with a Temporal workflow that asks for approval`.

**Lệnh kiểm tra:** `make test s=learning`, `make test s=hub_common`, `make morning-plan`. Gọi `verifier`.
**Tiêu chí xong:** mọi test workflow xanh; có 2 history thật được replay trong CI; Schedule hiện trong Temporal UI với giờ 07:00 `Asia/Ho_Chi_Minh`.

---

### Task 8: FE: trang Duyệt và chuông thông báo

**Model:** Sonnet. **Mục tiêu:** duyệt từ Hub; thấy thông báo chưa đọc.

**Files:**
- Create: `web/src/hub/approvals/{api.ts,ApprovalsPage.tsx,ApprovalCard.tsx}`, `web/src/hub/shell/NotificationBell.tsx`, test `*.test.tsx` cạnh mỗi file
- Modify: router của shell (route `/hub/approvals`), menu tĩnh của shell (mục "Duyệt" kèm số đang chờ), `web/src/hub/shell/` layout

**Interfaces:**
- Consumes: API `core` ở "Hợp đồng API".
- Produces: `useApprovals(status)`, `useDecide()`, `useNotifications()`, `useMarkRead()` (TanStack Query). Danh sách và số chưa đọc `refetchInterval: 30_000` (quyết định #3); dừng poll khi tab ẩn (`refetchIntervalInBackground: false`).
- `ApprovalCard`: tiêu đề, chi tiết, đồng hồ đếm ngược tới `expires_at`, hai nút. Bấm → nút khoá tới khi có kết quả (chặn bấm đúp, bài học P2). 409 → hiện "Đã được xử lý qua <kênh>" hoặc "Đã hết hạn" và làm mới danh sách; không hiện lỗi đỏ.
- `NotificationBell`: số chưa đọc từ `X-Unread-Count`, mở danh sách 20 mới nhất, bấm một thông báo → đánh dấu đã đọc; thông báo có `approval_id` dẫn tới `/hub/approvals`.

- [ ] **Bước 1: Test** (dán dòng FAIL vào `progress.md` trước khi code):

```ts
it("disables both buttons while a decision is in flight")
it("shows 'already decided' instead of an error on 409")
it("shows expired cards as expired without buttons")
it("polls pending approvals every 30 seconds")
it("bell shows unread count and marks a notification read on click")
```
- [ ] **Bước 2: Code** (dùng `frontend-design` cho bố cục, theo style shell hiện có).
- [ ] **Bước 3: Chạy thật:** `make web-check`; `make up profile="web learning engine"`, `make morning-plan` với một task quá hạn → Hub hiện chuông và thẻ duyệt → bấm Duyệt → task đổi hạn trong kanban.
- [ ] **Bước 4: Commit** `feat(web): approvals page and notification bell`.

**Tiêu chí xong:** test FE xanh; luồng thật ở bước 3 chạy được, có ảnh chụp hoặc mô tả trong `progress.md`.

---

### Task 9: Nghiệm thu: `engine-smoke`, e2e, CI, đo RAM

**Model:** Sonnet. **Mục tiêu:** ba tiêu chí §9 được chứng minh bằng test chạy lại được.

**Files:**
- Create: `services/learning/tests/smoke/test_engine.py`, `web/e2e/approvals.spec.ts`
- Modify: `Makefile` (`engine-smoke`), `.github/workflows/ci.yml` (`make up profile="web learning engine"`, chạy `engine-smoke`; profile `telegram` **không** bật trong CI), `tools/hub_tools/tests/unit/test_ci_workflow.py`, `docs/learn/harness.md`

**Interfaces:** `make engine-smoke` = `uv run pytest services/learning/tests/smoke/test_engine.py -m smoke` với stack đang chạy (cần profile `engine`).

- [ ] **Bước 1: Test smoke** (chạy trên stack thật):

```python
async def test_workflow_resumes_after_worker_is_killed(gateway, compose) -> None:
    # task quá hạn → make morning-plan → chờ approval pending → `docker compose kill learning-worker`
    # → duyệt qua gateway (token dev user) → `start learning-worker`
    # → workflow COMPLETED, result.rescheduled == 1, task có due_date hôm nay
async def test_concurrent_hub_and_telegram_decisions_only_one_succeeds(gateway, bot_token) -> None:
    # bot_token: token client telegram-bot lấy trong container core
    # 10 vòng: gather(decide qua gateway bằng token user, decide nội bộ bằng token bot)
    # → đúng một 200 mỗi vòng; workflow nhận đúng một kết quả
async def test_unanswered_approval_is_rejected_when_it_expires(gateway) -> None:
    # TTL 30 s qua HUB_LEARNING_MORNING_APPROVAL_TTL_SECONDS của stack smoke → chờ ≤ 60 s
    # → approval status expired, workflow result approval == EXPIRED, rescheduled == 0
async def test_core_keeps_serving_logins_when_temporal_is_down(gateway, compose) -> None: ...
```
- [ ] **Bước 2: E2E:** `approvals.spec.ts`: tạo approval bằng API → Hub hiện thẻ → bấm Duyệt → thẻ biến khỏi "đang chờ"; mở hai tab, cùng bấm → một tab hiện "đã xử lý".
- [ ] **Bước 3: Chạy thật:** `make up profile="web learning engine"`, `make smoke`, `make engine-smoke` 3 lần liên tiếp, `make e2e-up && make seed-dev-user && make e2e`.
- [ ] **Bước 4: Đo:** `docker stats --no-stream` toàn stack (kể cả `telegram-bot` chạy tay) so với bảng §8; `pg_stat_activity` sau `engine-smoke`. Ghi vào `learn/harness.md` và ADR-004. Đây là đầu vào cho đề xuất VPS trước P6 (§8).
- [ ] **Bước 5: CI:** đẩy lên nhánh và mở PR nháp **sau khi Khánh đồng ý push**; job ≤ 25 phút.
- [ ] **Bước 6: Commit** `test: prove P3 acceptance with engine smoke and e2e`.

**Tiêu chí xong:** ba smoke nghiệm thu xanh 3/3 lần ở máy và xanh trên CI.

---

### Task 10: Review bảo mật và đóng phase

**Model:** Sonnet viết tài liệu; **Opus** qua `reviewer` (điểm dừng §11.7a: "cuối P3").

- [ ] **Bước 1:** `mkdir -p .claude/tmp && git diff main...HEAD > .claude/tmp/review.diff`; gọi `reviewer` với trọng tâm: endpoint `auth/token` (lộ client tồn tại, timing, không có route ở gateway), kênh duyệt lấy từ token, chỉ `core` gửi signal, `chat_id`, `callback_data`, secret trong log và env, RetryPolicy của mọi activity, quyền DB của role `temporal`.
- [ ] **Bước 2:** sửa mọi mục "nên sửa" (test đỏ trước); mục không sửa ghi lý do vào `progress.md`. Chạy thêm `/code-review high`.
- [ ] **Bước 3:** `/phase-close`: `docs/learn/p3.md` (sơ đồ luồng duyệt và service token, 5–10 đoạn code `file:dòng`, khái niệm Python mới: `asyncio.TaskGroup`, determinism, `workflow.patched`; lỗi thường gặp; thứ tự đọc), `learn/harness.md` mục P3 (số đo, việc tốn nhất, chỉnh harness gì), các ADR 009–012 ở trạng thái "chấp nhận", `CLAUDE.md` của `core` và `telegram_bot` cập nhật.
- [ ] **Bước 4:** hỏi Khánh trước khi push và trước khi merge PR.

**Tiêu chí xong:** bảng Nghiệm thu P3 tick hết; CI xanh trên commit cuối; Khánh đồng ý merge.

---

## Nghiệm thu P3 (đối chiếu spec §9 và §3.4)

- [ ] Kill worker giữa workflow → workflow chạy tiếp và hoàn tất đúng (Task 9 `test_workflow_resumes_after_worker_is_killed`).
- [ ] Duyệt đồng thời từ Hub và Telegram → chỉ một lần thành công (Task 5 integration 20 vòng, Task 9 smoke).
- [ ] Hết hạn → từ chối (Task 7 time-skipping, Task 9 smoke).
- [ ] Có test replay trong CI với history thật (Task 7).
- [ ] Test P3 bắt buộc của §3.4: client credentials đúng scope (Task 3); `chat_id` lạ bị từ chối (Task 6); duyệt đồng thời (Task 5).
- [ ] Mọi activity có `RetryPolicy` rõ ràng (lint AST, Task 2).
- [ ] Workflow "kế hoạch buổi sáng" chạy theo Schedule và chạy tay được (Task 7).
- [ ] Smoke thật với Telegram có bằng chứng (Task 6).
- [ ] Connection và RAM đã đo lại, ghi ADR-004 và `harness.md` (Task 2, 9).
- [ ] Hook nhắc `progress.md` và skill `temporal-testing` (Task 0, 7).
- [ ] Review bảo mật bằng `reviewer` (Opus) đã xử lý (Task 10).
- [ ] CI xanh; `docs/learn/p3.md` và `docs/notes/p3/` đủ cho mọi task.

## Quyết định đã chốt cho P3

Khi làm task cứ theo bảng này, không hỏi lại. Spec giữ nguyên.

| # | Quyết định | Vì sao |
|---|---|---|
| 1 | Workflow buổi sáng như mô tả ở Task 7 (07:00, tóm tắt, duyệt dời hạn task quá hạn, TTL 2 giờ). | Khánh chốt 21/12/2026 (câu hỏi chặn 2). §9 chỉ nêu tên. |
| 2 | Chỉ `telegram-bot` giữ bot token; `core` gọi `POST /v1/messages` của bot. Bot nhận update bằng long polling. | Khánh chốt (câu 4). Bí mật nằm ở một nơi; local không có URL public. Webhook xét lại ở P6. |
| 3 | Thông báo Hub: bảng `core.notifications` + FE poll 30 s. | Khánh chốt (câu 3). SSE/WebSocket chưa cần với một người dùng. |
| 4 | Telegram dùng **aiogram 3.34**. | Async thuần; `python-telegram-bot` 22.8 đòi `httpx<0.29` xung đột với repo. ⚠️ aiogram chặn `pydantic<2.15`. |
| 5 | `auth/token` chỉ nội bộ (gateway không route), dạng `client_secret_post`, lỗi vừa là problem+json vừa có trường `error` OAuth. | Không client nào ngoài Compose network cần nó; §12.1 đòi RFC 9457, RFC 6749 đòi `error`. |
| 6 | `core` tự ký service token cho chính nó (`client:core`, `telegram:send`), không gọi HTTP tới chính mình. | `core` là IdP và đã giữ khoá ký. |
| 7 | `core` **không** có worker ở P3. | §4 ghi "Có (từ P3)" nhưng không workflow nào của P3 thuộc `core`: chờ duyệt nằm trong workflow của service yêu cầu (`ApprovalGate`). YAGNI (§10.6), tiết kiệm ~120 MB. Thêm khi có workflow của `core`. |
| 8 | Logic chờ duyệt ở `hub_common.temporal.approval`, không phải child workflow trong `core`. | P4 trading dùng lại; không có worker `core` (#7). |
| 9 | DB là sự thật, signal chỉ đánh thức. Commit rồi mới signal; signal lỗi thì log, không rollback. Tới hạn thì `expire` nguyên tử và theo bên thắng. | Không cần outbox; không treo khi mất signal (Review Focus 1, 2). ADR-012. ⚠️ P4 có thể cần thêm "quyết định quá cũ thì không đặt lệnh". |
| 10 | `ttl_seconds` 30–86 400; quyết định có kênh lấy từ `sub` của token. | Chặn giả kênh qua body; 30 s đủ ngắn cho smoke. |
| 11 | Notifier best-effort; lỗi không làm hỏng request gọi nó. | G2: bot chết không được làm hỏng login. |
| 12 | Temporal: image server + job `admin-tools` dựng schema, không `auto-setup`; shard 4; namespace `hub`, retention 7 ngày; DB `temporal`, `temporal_visibility`, role `temporal` trên Postgres chung. | Giống production; §8 ngân sách Postgres chung 512 MB. |
| 13 | RAM: `temporal` 384m, `temporal-ui` 128m (= 512 MB §8), `learning-worker` 128m, `telegram-bot` 128m. | §8; đo lại ở Task 9. |
| 14 | Compose profile mới: `engine` (Temporal, UI, `learning-worker`), `telegram` (bot). CI không bật `telegram`. | §8 chỉ bật cái đang làm; CI không có token bot thật. |
| 15 | Rút chung ở P3 chỉ health router và Dockerfile; phần DB vẫn copy tới P4. | Rule of three tính theo thứ thật sự lặp: bot không có DB. |
| 16 | Test workflow: time-skipping cho logic và thời gian; replay với history thật thu từ stack (`make temporal-history`), commit vào repo; kill worker chỉ ở smoke với Temporal thật. | §5.1, §10. |
| 17 | Hook nhắc `progress.md` là hook `Stop`, chỉ nhắc, không chặn. | Chặn sẽ làm Claude chạy thêm lượt tốn hạn mức (§11.7). |
| 18 | Mỗi lần push và merge đều hỏi Khánh. | Khánh yêu cầu 21/12/2026. |
