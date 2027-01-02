# P7: Ops, tự phục hồi có duyệt (plan chi tiết)

**Đích:** dừng một worker → hệ thống phát hiện trong 5 phút → Khánh duyệt trên Hub → worker được bật lại → có ghi log. Playbook ngoài whitelist bị từ chối, có test.

**Trạng thái:** ĐÃ DUYỆT 28/12/2026 (viết 26/12/2026). Q1–Q9 theo khuyến nghị; các điểm đổi ghi ở `docs/notes/p7/rulings.md`.

**Cách làm:** Khánh viết `services/ops/src/ops/domain/`. Claude viết test trước, cho xem test fail, chờ Khánh viết rồi review. Phần còn lại Claude viết.

**Thứ tự:** Task 0 → 1 → 2 → 3 → **6** → 4 → 5 → 7 → 8 → 9 → 10 → 11 → 12.

**Spec:** §3.2, §3.4, §4 (dòng ops), §4.4, §5.1, §5.2, §8, §9 (P7), §10, §12.1, §12.2.

**Kiến trúc:** service `ops` (API và worker Temporal) phát hiện và xin duyệt. Lệnh restart chạy ở **host**, qua một tiến trình riêng không có root và một script `sudo` tự đọc lại quyết định duyệt trong Postgres. Container `ops` chỉ gửi được một yêu cầu nhỏ, không cầm quyền nào trên máy chủ.

> Nhịp làm: mỗi task một phiên, một commit, code ở phiên chính, TDD. Người thực hiện đọc trước: `CLAUDE.md`, skill `code-conventions`, `temporal-testing`, và danh sách file trong `.claude/skills/new-service/SKILL.md`.

---

## 1. Quyết định (Khánh chốt 28/12/2026: theo hết khuyến nghị)

| # | Câu hỏi | Khuyến nghị và lý do |
|---|---|---|
| Q1 | `ansible-runner` chạy ở host hay trong container `ops`? | **Host.** Chạy trong container thì container phải giữ SSH key vào VPS; mất container là mất một shell trên máy chủ. |
| Q2 | Được restart những service nào? | **Chỉ `learning-worker`, `trading-worker`.** `core` hay `ops-worker` chết thì chính luồng duyệt không chạy được, nên không tự cứu được. |
| Q3 | Báo ra điện thoại bằng gì, khi staging không chạy `telegram-bot`? | **Bot cảnh báo có sẵn trên host.** Không có nó thì phải tự mở Hub mới biết có yêu cầu duyệt. |
| Q4 | Yêu cầu duyệt sống bao lâu, bao lâu thì hỏi lại? | **1 giờ, hỏi lại sau 6 giờ** nếu vẫn chết. Đủ để kịp thấy tin, không bị hỏi dồn cả đêm. |
| Q5 | Có nút "restart ngay" trên Hub không? | **Không, để sau.** Tiêu chí không cần, và đó là thêm một cửa vào. Vì vậy scope `ops:run` trong spec §3.4 chưa dùng. |
| Q6 | Lịch sử deploy đọc thẳng từ file hay chép vào DB? | **Đọc thẳng file.** Không có bước chép thì không có bản sao bị lệch, và trang này vẫn chạy khi Temporal chết. |
| Q7 | Cả VPS chết thì ai báo? | **Để P8** như ADR-018 đã ghi. Cần một dịch vụ ở ngoài VPS, là quyết định riêng. |
| Q8 | Ansible trên VPS dùng bản nào? | **`ansible-core` 2.21.7**, vì 2.22.1 của repo đòi Python ≥ 3.13 còn Ubuntu 24.04 có 3.12. |
| Q9 | Sửa spec ở những chỗ nêu ở mục 8? | **Có, ở Task 0**, sau khi Khánh đồng ý từng dòng. |

---

## 2. Trả lời sáu câu hỏi

### 2.1 Từ nút duyệt tới lệnh restart

```
Trình duyệt ─(1)→ core ─(2) signal→ Temporal ─(3)→ ops-worker
                    │                                 │ (4) Unix socket, một dòng JSON
              core.approvals                          ▼
                    ▲                       hub-runner@.service (host)
                    │                                 │ (5) ansible-runner, playbook trong whitelist
                    │ (7) đọc lại quyết định          ▼
                    └──────────── hub_restart.py ←─(6) sudo đúng một dạng lệnh
                                        │ (8) docker restart
```

| Chặng | Tiến trình | User | Quyền có ở chặng này |
|---|---|---|---|
| 1–2 | `core` | uid 10001 trong container | user có scope `approval:decide`; một câu `UPDATE` nguyên tử, rồi signal |
| 3 | `ops-worker` | uid 10001, bỏ hết capability, filesystem chỉ đọc | client `ops-worker`: `approval:create`, `approval:read`, `notify:send`. **Không** có `approval:decide` |
| 4 | socket `/run/hub-runner/runner.sock` | `hub-app` (uid 10001), mode 0600 | chỉ container có mount thư mục này mới tới được, tức chỉ `ops-worker` |
| 5 | `hub_runner.py`, một tiến trình cho mỗi kết nối | `hub-runner`, không shell, không nhóm `docker`, SSH không cho vào | chạy playbook thuộc whitelist, do root sở hữu |
| 6–8 | `hub_restart.py` | root qua `sudo -n` | sudoers chỉ khớp đúng tên script, đúng config, service trong danh sách, và một UUID |

**Kẻ chiếm được container `ops-worker` làm được gì, và bị chặn ở đâu:**

| Thử | Chặn bởi |
|---|---|
| Gọi playbook hay service khác | whitelist ở 4 lớp: domain của `ops`, `hub_runner`, sudoers, `hub_restart`. Có test so bốn danh sách |
| Restart khi chưa ai duyệt | `hub_restart` tự hỏi `core.approvals` bằng quyền root: đúng `kind`, đúng `details.service`, `approved`, quyết định chưa quá 15 phút. Role `ops_svc` không ghi được schema `core` |
| Dùng lại một lần duyệt cũ | mỗi `approval_id` dùng một lần: file `/var/lib/hub/restarts/<uuid>.json` tạo bằng `O_EXCL` |
| Tự duyệt | thiếu scope; `core` còn từ chối mọi client khác `telegram-bot` |
| Nhét lệnh vào tham số | đã thử thật: `{{ lookup('pipe','id') }}` trong `extravars` **chạy được lệnh**. Vì vậy `hub_runner` so tham số với danh sách và regex UUID trước khi gọi Ansible |
| Làm ngập socket | `MaxConnections=1`, giới hạn 4 KiB, 5 giây đọc, 180 giây chạy, `MemoryMax=256M` |
| Chiếm luôn được `hub-runner` | vẫn chỉ chạy được đúng một dạng lệnh `sudo`, và vẫn cần một lần duyệt thật |

**Còn lại, chấp nhận:** nó tạo được yêu cầu duyệt giả (người vẫn phải bấm, hậu quả tối đa là restart một worker); huỷ được yêu cầu đang chờ của service khác; và gọi được Temporal, vì frontend chưa có xác thực (ADR-009). Hai điểm sau đúng với **mọi** worker hiện nay, không do P7 sinh ra; đưa vào danh sách hardening của P8.

### 2.2 Phát hiện worker chết

`ops-worker` hỏi Temporal `DescribeTaskQueue` mỗi 60 giây: task queue `learning` và `trading` được poll lần cuối lúc nào. Không cần Docker, và bắt được cả worker còn sống mà không nhận việc.

Đo ngày 26/12/2026 trên dev server tạm (Temporal 1.33, SDK 1.38):

| Tình huống | `last_access_time` |
|---|---|
| Worker sống, rảnh | cũ nhất thấy được là 52 giây |
| Dừng êm (`docker stop`) | poller biến mất trong vòng 2 giây |
| SIGKILL | poller cũ vẫn nằm đó, thấy ở giây 182, mất trước giây 302 |

Vì vậy: coi là chết khi không có poller hoặc lần poll cuối quá **120 giây**, và phải **hỏng hai lần kiểm liên tiếp** (deploy tạo lại container nên có lúc vắng ngắn). Tệ nhất 120 + 60 + 60 = **4 phút**. Chỉ dựa vào "danh sách rỗng" thì SIGKILL đã vượt 5 phút.

| Chết | Ai báo |
|---|---|
| `learning-worker`, `trading-worker` | `ops-worker` mở sự cố và xin duyệt; `hub-watch` nhắn điện thoại |
| API `core`, `learning`, `trading` | trang Sức khoẻ; `hub-watch` nhắn điện thoại. Không tự restart |
| Temporal, `ops-worker`, Schedule bị xoá, worker treo | `hub-watch` trên host: container không chạy, hoặc lần kiểm cuối trong DB quá 10 phút |
| Postgres, `core` | `hub-watch` |
| Docker | `hub-watch` (không hỏi được Docker cũng là một lỗi phải báo) |
| Cả VPS, hoặc systemd | **không ai** (Q7) |

`hub-watch` là một systemd timer 2 phút, gửi thẳng Bot API qua `hub_backup.send_telegram`, không đi qua thứ nào nó đang canh.

### 2.3 Lịch sử deploy

`state.json` chỉ có bản hiện tại, bản trước và danh sách digest, **không có giờ hay kết quả**. Nên `hub_deploy.py` ghi thêm `/var/lib/hub/deploys/history.jsonl` mỗi khi kết thúc một lần deploy, rollback, khôi phục sau reboot hay `reinstall`. Thư mục này mount **chỉ đọc** vào container API `ops`, đọc lúc có request. Các lần deploy trước P7 không có trong lịch sử; không dựng lại từ journal.

### 2.4 Không đụng deploy, bảo trì, rollback

| Đang có | `hub_restart` làm gì |
|---|---|
| Deploy hoặc rollback đang chạy | dùng chung khoá `deploy.lock` (`hub_deploy.exclusive`), đợi 10 giây rồi trả `busy`; workflow thử lại mỗi phút, tối đa 5 lần |
| Deploy dở vì mất điện (`state.attempt`) | trả `busy`: để timer làm xong |
| Bảo trì để khôi phục | trả `refused: maintenance`, không bật gì |
| Tạm dừng cập nhật sau rollback | vẫn restart: container thuộc đúng bản đang chạy |
| Deploy vừa bật lại worker trong lúc chờ duyệt | workflow kiểm lại sau khi duyệt; đã sống thì ghi `recovered`, không restart |

`docker restart` giữ nguyên container, image và env, nên không cần file bí mật và không lệch bản. **Không dùng `compose up`.** Chiều ngược lại: khoá bị giữ khoảng 25 giây; timer deploy gặp khoá thì thoát 1 và chạy lại sau 2 phút, không nhắn tin. `hub-watch` bỏ lượt khi khoá đang bị giữ hoặc đang bảo trì.

Rollback về bản trước P7: `--remove-orphans` gỡ container `ops`, schema `ops` ở lại, `hub-watch` không đòi nhịp của `ops` khi không có container đó.

### 2.5 Thử ở đâu

| Phần | Máy dev và CI | Máy ảo | VPS |
|---|---|---|---|
| Quyết định, whitelist, workflow, replay, API, FE | ✔ | | |
| Phát hiện → duyệt → ghi log với Temporal và `core` thật | ✔ `make ops-smoke`, runner giả | | ✔ |
| `hub_restart` với Docker và Postgres thật | ✔ integration | ✔ | ✔ |
| `ansible-runner` thật trên Python 3.12 | ✔ integration | ✔ | ✔ |
| systemd socket, sudoers, user, quyền file | chỉ đọc file | ✔ `make vm-check` | ✔ |
| Container thật nối vào socket của host | | ✔ | ✔ |
| Tin Telegram thật, Let's Encrypt, RAM, chạy cùng timer thật | | | ✔ |

Máy dev **không có** runner: duyệt ở đó thì sự cố kết thúc `failed`, lý do `runner-unavailable`. Đó là hành vi đúng.

### 2.6 RAM thêm cho staging

| Thứ | Ước tính | Trần (`mem_limit`) |
|---|---|---|
| `ops` | ~130 MiB (như `trading`, đo 131) | 192 MiB |
| `ops-worker` | ~125 MiB (như `learning-worker`, đo 125) | 192 MiB |
| `hub-runner` khi rảnh | 0 (systemd giữ socket) | |
| `hub-runner` khi chạy | ~125 MiB trong vài giây (đo: 59 + 64 MiB, 1,4–2,1 giây chưa tính restart) | 256 MiB |

Tổng thêm khoảng **0,25 GB** thường trực, trần 0,38 GB.

> ⚠️ **GIẢ ĐỊNH CẦN XÁC NHẬN (A1):** staging đang dùng 1,5/7,9 GB. Đây là số đo **20 phút** sau lần deploy đầu, chưa phải 24 giờ. Số đo 24 giờ có sau 16:50 ngày 27/12/2026; điền vào đây: `1415/7940 MB, swap 223 MB` (đo 02/01/2027 sau **17 giờ**, chưa đủ 24: máy khởi động lại 20:30 UTC 01/01 để cài kernel mới; lần đo 17 giờ của P6 là 1414 MB). Quá 3 GB thì dừng, xem lại trước Task 2.

---

## 3. Ràng buộc chung

- Nhánh `p7-ops` từ `main` sau khi P6 merge. Merge một lần cuối phase, khi CI xanh.
- Hỏi Khánh trước **mỗi** lần chạm VPS. Không đọc `.env`, `var/secrets/`, `var/keys/`, `secrets/`, `~/.config/sops`.
- Repo công khai: không IP, email, bí mật.
- `deploy/host/*.py`: Python 3.12, chỉ thư viện chuẩn. Ngoại lệ duy nhất: `hub_runner.py` import `ansible_runner`, và import **bên trong** hàm gọi nó.
- Ansible chỉ dùng `ansible.builtin`. Mọi thứ tải về có checksum hoặc hash.
- Không sửa workflow cũ và history cũ. Mỗi activity có `retry_policy=`.
- Tên tránh nhầm: `ops` là user quản trị trên VPS (P6) và cũng là service mới. User của runner là `hub-runner`.
- Mỗi task xong: chạy lệnh kiểm, viết `docs/notes/p7/task-NN-*.md` (đã làm gì, **vì sao**, kiểm thế nào, dễ sai), cập nhật `docs/progress.md` và `docs/learn/p7.md`, tick plan, commit.

**Dependency mới:** không có trong `uv.lock`. Chỉ trên VPS, trong venv riêng: `ansible-core==2.21.7`, `ansible-runner==2.4.3` và phụ thuộc của chúng, ghim bằng hash; gói apt `python3-venv`.

**ADR cần viết (Task 0):** 022 runner trên host và xác minh duyệt ở chặng cuối · 023 phát hiện bằng poller Temporal, `hub-watch` canh từ host · 024 lịch sử deploy là file do host ghi.

## 4. Năm tình huống dễ vỡ nhất

1. Duyệt đúng lúc VPS đang cài bản mới → không restart giữa chừng, chờ rồi kiểm lại (Task 4, 6).
2. Worker tự sống lại trước khi duyệt → không restart thừa, sự cố đóng `recovered` (Task 6).
3. Từ chối hoặc bỏ mặc → không bị hỏi lại mỗi phút (Task 6).
4. `ops-worker` chết ngay sau khi gửi lệnh restart → không restart lần hai, kết quả vẫn được ghi (Task 4, 6).
5. File lịch sử thiếu, hỏng một dòng, hoặc đang được ghi → trang vẫn mở, phần đọc được vẫn hiện (Task 8).

---

## 5. Các task

### Task 0: Quyết định, ADR, spec
- [x] Ghi lựa chọn Q1–Q9 vào mục 1 và `docs/notes/p7/rulings.md` (mẫu: quyết định, vì sao, giá nếu sai).
- [x] Viết ADR-022, 023, 024. Sửa spec **chỉ** những dòng Khánh đã đồng ý ở mục 8, thêm một dòng nhật ký thay đổi.
- [x] Điền số RAM 24 giờ vào A1. (Đo sau 17 giờ; Khánh đồng ý chốt số này 02/01/2027.)
- [x] Commit `docs: plan P7 and record the ops decisions`.

**Kiểm:** `git diff main -- docs/spec.md` chỉ có đúng các dòng đã duyệt; `make test s=hub_tools`.

### Task 1: Luồng duyệt trả về cả id
- [x] Test đỏ, rồi thêm vào `hub_common/temporal/approval.py`.
- [x] Commit `feat(common): let a workflow learn the id of its approval`.

**File:** sửa `libs/hub_common/src/hub_common/temporal/approval.py`, `tests/workflow/test_approval_gate.py`, `tests/support/approval_probe.py`.

**Interface**
```python
@dataclass(frozen=True, slots=True, kw_only=True)
class ApprovalResult:
    id: str
    outcome: ApprovalOutcome


async def ask_approval(spec: ApprovalSpec) -> ApprovalResult: ...
async def request_approval(spec: ApprovalSpec) -> ApprovalOutcome:  # giữ nguyên chữ ký
    return (await ask_approval(spec)).outcome
```
Chuỗi activity, signal và timer không đổi, nên không cần `workflow.patched`.

**Test:** `test_the_result_names_the_approval_core_created`, `test_request_approval_still_returns_only_the_outcome`.

**Kiểm:** `make test s=hub_common`; `uv run pytest services/learning/tests/workflow/test_replay.py services/trading/tests/workflow` xanh mà **không** đổi file history nào.

### Task 2: Khung service `ops`
- [x] Làm theo skill `new-service`, chép từ `services/trading`. Chưa có workflow, chưa có worker.
- [x] Commit `feat(ops): add the service skeleton behind the gateway`.

**Tạo:** `services/ops/` (`CLAUDE.md` ≤ 60 dòng, `pyproject.toml` tên `hub-ops`, `alembic.ini`, `migrations/versions/0001_baseline.py`, `src/ops/...`, `tests/{unit,integration,smoke,support}`).

**Sửa:** `pyproject.toml`, `uv.lock`, `.importlinter` (mọi contract có liệt kê service), `compose.yaml`, `observability.yaml`, `staging.yaml`, `staging.env` (thêm profile `ops`), `staging.json`, `deploy/traefik/dynamic{,-staging}/{middlewares,routes}.yaml`, `registry.yaml`, `registry.e2e.yaml`, `Makefile`, `monitoring_targets.py`, `release_manifest.py` (`IMAGES`), `ci.yml` (matrix và `outputs`, profile `ops`), `staging_secrets.py` (`GENERATED`), các test đang canh những file đó.

**Giá trị cố định**
- Role `ops_svc`, schema `ops` và `HUB_DB_PASSWORD_OPS` **đã có** từ P0. Không thêm lại.
- Compose profile: `ops` cho `ops-migrate` và `ops`; `ops-worker` cho worker (thêm ở Task 6). `mem_limit: 192m`.
- `ops` và `ops-worker`: `cap_drop: [ALL]`, `security_opt: ["no-new-privileges:true"]`, `read_only: true`, `tmpfs: [/tmp]`.
- Scope đọc: `ops:read`. Thêm vào `seed-dev-user`.
- `staging.json`: health `{"path": "/api/ops/v1/health", "status": 401}`.
- Registry: `{name: ops, url: "http://ops:8000", title: "Vận hành", icon: server, order: 40}`. `Menu.tsx` chưa dùng `icon`, nên không phải sửa FE.
- `OpsSettings` (`HUB_OPS_`): `log_level="INFO"`, `readiness_timeout_seconds=2`, `core_url="http://core:8000"`, `request_timeout_seconds=10`, `runner_socket=/run/hub-runner/runner.sock`, `deploys_file=/deploys/history.jsonl`, `approval_ttl_seconds=3600`, `ask_again_seconds=21600`, `watched` (mặc định đủ năm component ở Task 3).
- WATCH: `HUB_OPS_WATCHED` trong `compose.yaml` là `core,learning,trading,learning-worker`; `staging.yaml` thêm `trading-worker`. Máy dev và CI thường không chạy `trading-worker`: canh nó ở đó thì `ops` xin duyệt mãi.
- `GET /v1/health` ở task này trả `{"checked_at": null, "components": []}`.

**Test:** `test_health.py`, `test_manifest.py`, `test_auth.py`, `test_migrations.py` như `trading`; `test_health_page_needs_the_read_scope` (thiếu token 401, thiếu scope 403). Trong `test_staging_compose.py`: thêm `ops` vào tập service, thêm `test_ops_holds_no_docker_socket_and_no_capability`.

**Kiểm:** `make check`; `make up profile="web learning engine trading ops"`; `make seed-dev-user`; `make smoke`; `make down`.

### Task 3: Phát hiện worker chết
- [x] Domain trước, rồi probe, rồi DB, rồi API.
- [x] Commit `feat(ops): tell which services are down`.

**File:** `ops/domain/{errors,health,playbooks}.py`; `ops/application/{ports,check_health,queries,paging}.py`; `ops/adapters/temporal/pollers.py`, `ops/adapters/service_probe.py`, `ops/adapters/db/{tables,statuses,incidents}.py`, `ops/adapters/http/{health,incidents}.py`; migration `0002_health.py`.

**Interface**
```python
# domain/playbooks.py
class Playbook(StrEnum):
    RESTART_SERVICE = "restart_service"


class RestartableService(StrEnum):
    LEARNING_WORKER = "learning-worker"
    TRADING_WORKER = "trading-worker"


@dataclass(frozen=True, slots=True, kw_only=True)
class PlaybookRequest:
    playbook: Playbook
    service: RestartableService
    approval_id: uuid.UUID


def allow(playbook: str, service: str, approval_id: str) -> PlaybookRequest:
    ...
    # PlaybookNotAllowed, ServiceNotAllowed, InvalidApprovalId (cây OpsError)


# domain/health.py
STALE_AFTER: Final = timedelta(seconds=120)
MISSES_BEFORE_DOWN: Final = 2


@dataclass(frozen=True, slots=True, kw_only=True)
class ComponentStatus:
    component: str
    healthy: bool  # False chỉ khi misses >= MISSES_BEFORE_DOWN
    misses: int
    detail: str  # "ok", "no poller", "last poll 184 s ago", "not ready"
    checked_at: datetime
    changed_at: datetime


def is_polling(last_poll: datetime | None, now: datetime) -> bool: ...
def next_status(
    previous: ComponentStatus | None, *, component: str, problem: str | None, now: datetime
) -> ComponentStatus:
    ...
    # problem=None là khoẻ (detail thành "ok"); có chữ là hỏng một lần (detail là chính nó)


# application/ports.py
class WorkerProbe(Protocol):
    async def last_poll(self, task_queue: str) -> datetime | None: ...


class ServiceProbe(Protocol):
    async def is_ready(self, component: str) -> bool: ...
```
- `last_poll`: gọi `describe_task_queue` cho cả hai loại `WORKFLOW` và `ACTIVITY`, lấy lần poll mới nhất của **mỗi loại**, trả về cái **cũ hơn**; một loại không có poller thì trả `None`.
- Component: `learning-worker` ↔ queue `learning`, `trading-worker` ↔ queue `trading`; `core`, `learning`, `trading` ↔ `GET http://<tên>:8000/health/ready`, timeout 3 giây. Chỉ kiểm component có trong `settings.watched`, song song bằng `TaskGroup`. Tên lạ trong `watched` thì service không khởi động.
- Temporal không trả lời thì ném `ProbeUnavailable`. **Không** được ghi thành "mọi worker đều chết".
- Bảng `ops.component_status` (PK `component`). Bảng `ops.incidents`: `id uuid`, `component`, `status`, `detail`, `workflow_id`, `approval_id uuid null`, `opened_at`, `closed_at null`; unique index một phần trên `component` khi `closed_at IS NULL`; `status` ∈ `awaiting_approval, restarting, restarted, recovered, declined, expired, failed`. Bảng `ops.playbook_runs`: `id uuid`, `incident_id` FK, `playbook`, `service`, `approval_id`, `requested_at`, `finished_at null`, `status` ∈ `running, restarted, refused, busy, failed`, `reason null`.
- API, đều cần `ops:read`: `GET /v1/health`, `GET /v1/incidents?limit&cursor`, `GET /v1/incidents/{id}` (kèm `runs`).

**Test**
- Unit: `test_a_worker_that_polled_52_seconds_ago_is_alive`, `test_a_poll_older_than_two_minutes_is_a_miss`, `test_one_miss_is_not_down_yet`, `test_two_misses_in_a_row_are_down`, `test_one_good_check_clears_the_misses`, `test_changed_at_moves_only_when_the_state_changes`, `test_a_component_that_is_not_watched_is_never_down`, `test_playbook_outside_the_whitelist_is_refused` (tham số: `site.yaml`, `../site`, `restart_service.yaml`, chuỗi rỗng, `RESTART_SERVICE`), `test_service_outside_the_whitelist_is_refused` (`core`, `postgres`, `learning-worker; id`, `{{ lookup('pipe','id') }}`).
- Integration: `test_a_second_open_incident_for_the_same_service_is_refused`, `test_statuses_survive_a_restart_of_the_worker`, `test_incidents_are_paged_newest_first`.
- `tests/workflow/test_pollers.py` (`local_temporal_env`, server thật): `test_a_running_worker_is_seen_polling`, `test_a_worker_that_stopped_is_not_seen`, `test_an_activity_only_gap_counts_as_not_polling`, `test_an_unreachable_temporal_is_not_a_dead_worker`.

**Kiểm:** `make test s=ops`; `make lint types imports`.

### Task 4: Script restart chạy bằng root (Opus, vì là cửa quyền root)
- [x] Quyết định viết và test với host giả, rồi mới tới Docker thật.
- [x] Gọi `reviewer` riêng cho task này cùng Task 5.
- [x] Commit `feat(deploy): restart a service only with an approval of its own`.

**Tạo:** `deploy/host/hub_restart.py`; `tools/hub_tools/tests/unit/test_hub_restart.py`; `tools/hub_tools/tests/integration/test_restart_round_trip.py`. **Sửa:** `hub_scripts` trong role `hub`.

**Interface**
```python
SERVICES: Final = ("learning-worker", "trading-worker")
APPROVAL_KIND: Final = "ops.restart-service"
APPROVAL_MAX_AGE_SECONDS: Final = 900
STOP_SECONDS: Final = 10
STEADY_SECONDS: Final = 5


class Status(enum.StrEnum):
    RESTARTED, REFUSED, BUSY, FAILED  # giá trị là chữ thường


@dataclass(frozen=True, slots=True, kw_only=True)
class Result:
    status: Status
    reason: str  # slug, "" khi restarted
    before: str = ""  # trạng thái container trước khi restart, vd "exited"


def restart(host: RestartHost, *, service: str, approval_id: str) -> Result: ...
def main(
    argv: Sequence[str],
) -> int: ...  # in đúng một dòng JSON; 0 restarted, 3 refused, 4 busy, 1 failed
```
Lệnh: `/usr/bin/python3 /usr/local/lib/hub/hub_restart.py --config /etc/hub/deploy.toml --service <tên> --approval <uuid>`.

**Thứ tự bắt buộc**
1. `--service` thuộc `SERVICES`, `--approval` khớp UUID chữ thường dạng chuẩn.
2. `hub_deploy.exclusive(state_dir, wait=10)`. Không được → `busy: deploy-running`.
3. `in_maintenance()` → `refused: maintenance`. Không đọc được cờ → `failed`, không coi là "không bảo trì".
4. `state.attempt` còn → `busy: deploy-unfinished`. Chưa có `current` → `refused: nothing-installed`.
5. Hỏi Postgres qua `docker exec psql`: một câu trả `t` hoặc `f`, gồm `status='approved'`, `kind`, `details->>'service'`, `decided_via IS NOT NULL`, `decided_at` trong 900 giây theo **đồng hồ của Postgres**. Không phải `t` → `refused: not-approved`.
6. Đúng một container có label project, service và `oneoff=False` → không thì `refused: no-container`.
7. Tạo `/var/lib/hub/restarts/<uuid>.json` bằng `O_CREAT|O_EXCL`, fsync. Đã có → `refused: approval-used`.
8. `docker restart --time 10 <id>`, đợi 5 giây, kiểm `Running` và `RestartCount` đứng yên. Không → `failed: not-running`.
9. Ghi kết quả vào file ở bước 7 và một dòng journal.

Tái dùng `DockerHost`, `StateStore`, `load_config` của `hub_deploy`. Cần gì đang private thì thêm phương thức public nhỏ ở đó, không chép code.

**Test unit:** `test_an_approved_request_restarts_the_container`, `test_nothing_is_restarted_without_an_approval`, `test_an_approval_for_another_service_is_refused`, `test_an_approval_works_once`, `test_a_running_deploy_makes_it_busy`, `test_an_interrupted_deploy_makes_it_busy`, `test_maintenance_refuses`, `test_unreadable_maintenance_mark_restarts_nothing`, `test_busy_and_maintenance_do_not_use_up_the_approval`, `test_paused_updates_do_not_stop_a_restart`, `test_the_output_is_one_json_line_without_command_output`.

**Test integration** (Postgres và busybox thật, project tạm): `test_a_stopped_container_runs_again_unchanged` (cùng id container và cùng image), `test_an_old_approval_is_refused`, `test_a_pending_rejected_or_expired_approval_is_refused`, `test_two_calls_at_once_restart_once`.

**Kiểm:** `uv run pytest tools/hub_tools/tests/unit/test_hub_restart.py tools/hub_tools/tests/integration/test_restart_round_trip.py tools/hub_tools/tests/unit/test_hub_deploy.py`; `make lint types`.

### Task 5: Runner không có root, socket, Ansible (Opus)
- [x] Commit `feat(ansible): run whitelisted playbooks as a user without root`.

**Tạo**
- `deploy/host/hub_runner.py`, `deploy/host/hub-runner.socket`, `deploy/host/hub-runner@.service`, `deploy/host/playbooks/restart_service.yaml`.
- `deploy/ansible/roles/runner/{defaults,tasks,handlers,templates,files}`: `sudoers.j2`, `tmpfiles.conf`, `requirements.in`, `requirements.txt` (sinh bằng `uv pip compile --generate-hashes --python-version 3.12`).
- Test: `unit/test_hub_runner.py`, `unit/test_runner_files.py`, `integration/test_runner_playbook.py`, `tests/vm/test_runner.py`.

**Sửa:** `site.yaml` (role `runner` ngay sau `hub`), `hub_units`, `hub_scripts`, `Makefile` (`ansible-check` kiểm thêm playbook mới), `pyproject.toml` (mypy bỏ qua import `ansible_runner`), `test_ansible_files.py`.

**Giao thức:** một kết nối, một dòng JSON mỗi chiều, ≤ 4096 byte.
```
→ {"version": 1, "playbook": "restart_service", "service": "learning-worker", "approval_id": "<uuid>"}
← {"version": 1, "status": "restarted|refused|busy|failed", "reason": "<slug>"}
```
Khoá JSON phải **đúng** bốn tên trên; thừa hay thiếu → `refused: bad-request`. Ngoài danh sách → `playbook-not-allowed`, `service-not-allowed`.

**Interface**
```python
PLAYBOOKS: Final = {"restart_service": "restart_service.yaml"}
type Play = Callable[[str, Mapping[str, str]], Answer]


def parse(raw: bytes) -> Request: ...  # RequestRefused(reason)
def answer(raw: bytes, play: Play) -> Answer: ...  # không bao giờ ném lỗi ra socket
def play_with_ansible(playbook: str, variables: Mapping[str, str]) -> Answer: ...
```
`play_with_ansible`: `private_data_dir` tạm trong `/tmp` riêng, `project_dir=/usr/local/lib/hub/playbooks`, inventory `localhost ansible_connection=local`, `ANSIBLE_HOME` trong thư mục tạm, `quiet=True`, `timeout=150`. Kết quả đọc từ `event_data.res.stdout` của task `Restart the service` (cả `runner_on_ok` và `runner_on_failed`; đã thử, chạy được). Không đọc được JSON → `failed: no-result`.

**Playbook:** một task `ansible.builtin.command` với `argv` (không `shell`): `sudo -n` rồi đúng lệnh ở Task 4. `gather_facts: false`.

**Host**
- User `hub-app` uid 10001, nologin (đặt tên cho uid của container). User hệ thống `hub-runner`, nologin, không nhóm phụ.
- `tmpfiles.d`: `/run/hub-runner` 0755 root. Mount **thư mục**, không mount file socket: socket tạo lại thì container vẫn thấy.
- Socket: `ListenStream=/run/hub-runner/runner.sock`, `SocketUser=hub-app`, `SocketMode=0600`, `Accept=yes`, `MaxConnections=1`.
- Service: `User=hub-runner`, `StandardInput=socket`, `StandardOutput=socket`, `StandardError=journal`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/hub`, `ProtectHome=yes`, `PrivateTmp=yes`, `RuntimeMaxSec=180`, `MemoryMax=256M`, `TasksMax=64`. `ExecStart` dùng Python của venv `/opt/hub-runner/venv`.
- WATCH: **không** đặt `NoNewPrivileges=true` và các tuỳ chọn kéo nó theo (`PrivateDevices`, `SystemCallFilter`, `RestrictAddressFamilies`...): `sudo` sẽ hỏng. Ghi lý do vào unit.
- venv: `ansible.builtin.pip` với `--require-hashes --only-binary=:all:`. Playbook, script và venv đều `root:root`, `hub-runner` không ghi được.
- `/etc/sudoers.d/hub-runner`: một dòng, regex có `^` và `$`, service là `(learning-worker|trading-worker)`, UUID là `[0-9a-f]{8}-...`. Không có dấu `*`. Kiểm bằng `visudo -cf`.

**Test unit:** `test_playbook_outside_the_whitelist_never_reaches_ansible`, `test_a_template_in_a_value_never_reaches_ansible`, `test_an_extra_key_is_refused`, `test_an_oversized_or_broken_request_is_refused`, `test_a_crash_answers_failed_without_details`, `test_every_layer_allows_the_same_services` (domain `ops`, `hub_runner`, `hub_restart`, sudoers, và là service có thật trong Compose staging), `test_sudoers_allow_one_command_shape`, `test_the_runner_user_has_no_shell_and_no_docker_group`, `test_the_runner_unit_can_still_use_sudo`, `test_every_runner_dependency_is_hashed`.

**Test integration:** `test_the_real_playbook_passes_the_answer_on`: chạy `hub_runner` bằng `uv run --no-project --python 3.12 --with-requirements <requirements.txt>`, `sudo` thay bằng một script tạm đứng đầu `PATH`.

**Test máy ảo** (`make vm-check`; container và bảng `core.approvals` tạm, dọn sau khi xong): `test_an_approved_restart_goes_through_every_step`, `test_an_unapproved_restart_changes_nothing`, `test_other_users_cannot_open_the_socket`, `test_the_runner_user_can_do_nothing_else_with_sudo` (`id`, `docker ps`, đổi `--config`, thêm tham số), `test_a_container_reaches_the_socket_through_the_mounted_folder`, `test_the_socket_is_back_after_a_reboot`.

**Kiểm:** `make ansible-check`; `make test s=hub_tools`; `make down` rồi `make vm-up`, `make vm-check` (gồm `test_second_run_changes_nothing`), `make vm-down`.

### Task 6: Workflow phục hồi
- [x] Commit `feat(ops): ask before restarting a dead worker and record what happened`.

**Domain (Khánh viết), `ops/domain/recovery.py`**
```python
MAX_BUSY_ANSWERS: Final = 5


class NextStep(StrEnum):
    RESTART = "restart"
    RECOVERED = "recovered"
    GIVE_UP = "give_up"


def next_step(*, still_down: bool, busy_answers: int) -> NextStep: ...
```
Workflow gọi hàm này ở bước 4. Test: `test_a_service_that_is_back_needs_no_restart`, `test_a_dead_service_is_restarted`, `test_a_server_that_stays_busy_is_given_up`, `test_back_beats_busy`.

**File:** `ops/adapters/temporal/{workflows,activities,schedule}.py`, `ops/adapters/runner_socket.py`, `ops/application/recover.py`, `ops/worker.py`, `ops/bootstrap.py` (`build_worker_dependencies`); Compose `ops-worker`; `staging.yaml` mount `/run/hub-runner:/run/hub-runner:ro` **chỉ** vào `ops-worker`; `staging.env` thêm profile `ops-worker`; client `ops-worker` trong `staging.json` và `Makefile`; secret `HUB_SERVICE_SECRET_OPS_WORKER` trong `GENERATED`, `env_file.py`, `.env.example`.

**`HealthCheckWorkflow`** — Schedule `ops.health-check`, mỗi 60 giây, overlap `SKIP`, catchup 1 phút, task queue `ops`:
1. Activity `check_components` (`HTTP_CALL`, 30 giây): kiểm, lưu `component_status`, trả về các `RestartableService` đang chết.
2. Mỗi service: `start_child_workflow(RecoverWorkflow, id="ops.recover.<service>", parent_close_policy=ABANDON, id_reuse_policy=ALLOW_DUPLICATE)`. `WorkflowAlreadyStartedError` thì bỏ qua. ID này là thứ bảo đảm mỗi service chỉ có một yêu cầu đang chờ.

**`RecoverWorkflow(RecoverInput(service, detail, approval_ttl_seconds, ask_again_seconds))`:**
1. `open_incident` (`OUTAGE_TOLERANT`), idempotent theo `workflow_id` + `run_id`.
2. `ask_approval(kind="ops.restart-service", title="Khởi động lại <service>?", details={"service", "problem", "since"})`.
3. Không duyệt → ghi `declined` hoặc `expired`, sang bước 6.
4. Duyệt → `is_down(service)`. Đã sống → `recovered`, kết thúc. Còn chết → `run_playbook` (`NO_RETRY`, `start_to_close` 200 giây). `busy` → `workflow.sleep(60)`, về đầu bước 4, tối đa 5 lần rồi `failed`.
5. Kết quả khác `busy` hoặc activity lỗi hay quá giờ: **không gửi lại**. Kiểm `is_down` mỗi 15 giây, tối đa 3 phút. Sống → `restarted`; không → `failed`. Gửi thông báo Hub (`ops.recovery`).
6. `declined`, `expired`, `failed`: kiểm mỗi 5 phút tới khi service sống (đóng sự cố) hoặc hết `ask_again_seconds`, rồi kết thúc. Lần kiểm sau mở sự cố mới.

`is_down` hỏi Temporal trực tiếp, không đọc DB. `RunnerSocket(path, timeout=190).run(PlaybookRequest) -> RunResult` dùng `asyncio.open_unix_connection`; không nối được → `failed: runner-unavailable`. Mọi lần gọi ghi `playbook_runs` **trước** khi gửi, cập nhật sau khi có trả lời.

**Test workflow** (`time_skipping_env`, activity giả): `test_an_approved_restart_is_recorded`, `test_a_rejected_request_restarts_nothing`, `test_an_expired_request_restarts_nothing`, `test_a_service_that_came_back_is_not_restarted`, `test_a_busy_server_is_asked_again`, `test_a_lost_answer_never_restarts_twice`, `test_a_declined_service_is_not_asked_about_again_for_six_hours`, `test_two_checks_start_one_recovery`, `test_a_failed_restart_is_told`. `test_schedule.py` dùng `local_temporal_env`. Unit cho `RunnerSocket` với server socket thật trong thư mục tạm: `test_a_missing_socket_is_reported_not_raised`, `test_a_cut_answer_is_a_failure`. Compose: `test_only_the_ops_worker_reaches_the_runner`, `test_staging_watches_both_workers`.

**Kiểm:** `make check`; `make up profile="web learning engine trading ops ops-worker"`; `make seed-service-clients`; chờ 3 phút, trang `/api/ops/v1/health` có `checked_at` mới và `make temporal-history` lấy được một `ops.health-check` đã `COMPLETED`; `make down`.

### Task 7: `hub-watch`, canh từ host
- [x] Commit `feat(deploy): tell when a container or the ops worker is dead`.

**File:** tạo `deploy/host/hub_watch.py`, `hub-watch.{service,timer}`, `unit/test_hub_watch.py`; sửa role `hub` (`hub_scripts`, `hub_units`, `hub_timers`), `hub_deploy.py` (một phương thức public `statuses() -> dict[str, str]`), `docs/runbooks/deploy-staging.md` (bảng tin nhắn).

**Interface**
```python
CHECKS_BEFORE_TELLING: Final = 3
HEARTBEAT_SECONDS: Final = 600


def problems(host: WatchHost) -> dict[str, str]: ...  # component -> lý do
def decide(
    before: WatchState, found: Mapping[str, str]
) -> tuple[WatchState, list[str]]: ...  # tin cần gửi
```
- Timer: `OnBootSec=5min`, `OnUnitInactiveSec=2min`. State `/var/lib/hub/watch.json`, hỏng thì bắt đầu lại từ rỗng.
- Hỏng 3 lần liên tiếp thì nhắn **một** lần; hết hỏng nhắn một lần. Gửi lỗi thì lần sau gửi lại.
- Nhịp `ops`: tuổi của `max(checked_at)` trong `ops.component_status`. Chỉ hỏi khi có container `ops-worker` và có bảng.
- Bỏ lượt (giữ nguyên bộ đếm) khi đang bảo trì, khoá deploy đang bị giữ, hoặc chưa có bản nào cài.
- Tin về hai worker trong whitelist có thêm câu "Mở Hub, mục Duyệt".

**Test:** `test_a_dead_container_is_told_after_three_checks`, `test_it_is_told_once_and_again_when_it_is_over`, `test_a_deploy_or_a_restore_is_not_an_alarm`, `test_a_silent_ops_worker_is_told`, `test_a_release_without_ops_is_not_an_alarm`, `test_docker_that_does_not_answer_is_told`, `test_a_message_that_was_not_sent_is_sent_later`, `test_a_worker_message_points_to_the_approval`.

**Kiểm:** `make test s=hub_tools`; `make ansible-check`.

### Task 8: Lịch sử deploy
- [ ] Commit `feat(ops): show the history of deploys`.

**File:** sửa `deploy/host/hub_deploy.py`, `unit/test_hub_deploy.py`, `integration/test_deploy_round_trip.py`, `staging.yaml` (mount `/var/lib/hub/deploys:/deploys:ro` vào `ops`), role `hub` (thư mục 0755); tạo `ops/domain/deploys.py`, `ops/adapters/deploy_history.py`, `ops/adapters/http/deploys.py`.

**Một dòng của `history.jsonl`**
```json
{"id": "<uuid4 hex>", "at": "2026-12-28T03:00:00Z", "kind": "deploy", "commit": "<40 hex>", "running": "<40 hex hoặc null>", "outcome": "went-back", "problem": "it is not healthy"}
```
- `kind` ∈ `deploy, rollback, restore, reinstall`; `outcome` ∈ `installed, went-back, failed, broken, restored`. `running` là bản chạy sau đó. `problem` chỉ lấy từ các câu cố định trong code, không bao giờ là output của lệnh.
- `Host.record(event: Event) -> None`, **không bao giờ ném lỗi** (như `notify`): ghi lịch sử hỏng không được làm hỏng deploy.
- Ghi: đọc file cũ, thêm dòng, giữ 500 dòng cuối, ghi file tạm mode 0644, fsync, `os.replace`.
- Gọi ở `_conclude`, `reinstall`, `_restore`. Ở `_restore` chỉ ghi lần đầu (`not known`): bản hỏng được thử lại mỗi 2 phút, ghi hết là ngập file.
- Không đổi định dạng `state.json`.
- API `GET /v1/deploys?limit&cursor` (`ops:read`): `{"available": bool, "items": [...], "next_cursor": ...}`, mới nhất trước. Không có file → `available: false`. Dòng hỏng thì bỏ qua và log. Đọc file bằng `asyncio.to_thread`.

**Test:** `test_every_finished_deploy_is_recorded`, `test_a_release_that_went_back_names_the_problem_and_what_runs`, `test_a_history_that_cannot_be_written_does_not_stop_the_deploy`, `test_a_broken_release_is_recorded_once_not_every_two_minutes`, `test_only_the_last_500_events_are_kept`, `test_the_history_is_readable_by_the_container`; phía `ops`: `test_a_missing_file_is_not_an_error`, `test_a_damaged_line_hides_only_itself`, `test_deploys_are_paged_newest_first`.

**Kiểm:** `uv run pytest tools/hub_tools/tests/unit/test_hub_deploy.py tools/hub_tools/tests/integration/test_deploy_round_trip.py`; `make test s=ops`.

### Task 9: Trang Vận hành trên Hub
- [ ] Commit `feat(web): add the ops pages`.

**File:** `web/src/modules/ops/{index.ts,api.ts,labels.ts,HealthPage.tsx,IncidentsPage.tsx,DeploysPage.tsx}`; test `web/tests/ops/*.test.tsx`; menu trong `ops/adapters/http/manifest.py`; e2e `web/e2e/ops.spec.ts`. Chép khuôn từ `modules/trading` (polling 30 giây, `data-table`, nút "Tải thêm").

- `/hub/ops/health`: tên, trạng thái, chi tiết, kiểm lúc nào. `checked_at` cũ hơn 3 phút → cảnh báo "Số liệu đã cũ: ops-worker hoặc Temporal có thể đang chết".
- `/hub/ops/incidents`: danh sách; mở dòng thì thấy các lần chạy playbook. `awaiting_approval` có link sang `/hub/approvals`.
- `/hub/ops/deploys`: giờ, loại, commit 7 ký tự, kết quả, lý do. `available: false` → "Máy này không có lịch sử deploy".
- Trạng thái phải đọc được bằng chữ, không chỉ bằng màu.

**Test:** `shows_which_service_is_down`, `warns_when_the_numbers_are_old`, `links_a_waiting_incident_to_the_approvals`, `shows_a_deploy_that_went_back_and_why`, `says_when_there_is_no_history`.

**Kiểm:** `make web-check`; `make e2e-up` (thêm profile `ops`), `make seed-dev-user`, `make e2e`.

### Task 10: Nghiệm thu trên máy dev, CI và máy ảo
- [ ] Commit `test(ops): recover a stopped worker end to end`.

**File:** `deploy/compose/ops-smoke.yaml`, `services/ops/tests/smoke/test_recovery.py`, `Makefile` (`ops-smoke`; loại file này khỏi `make smoke`), `ci.yml` (bước `make ops-smoke` sau `make engine-smoke`), history thật trong `services/ops/tests/workflow/histories/`.

- `ops-smoke.yaml` thêm container `runner-fake` dùng image của `ops`, chia sẻ socket qua **named volume** (không phụ thuộc cách Docker Desktop mount socket từ WSL). Nó ghi lại yêu cầu, đợi 20 giây rồi trả `restarted`. Chính test `docker start` worker trong 20 giây đó. Code ở `services/ops/tests/support/runner_fake.py`, mount chỉ đọc vào container; chạy bằng root trong container đó và `chmod 0666` socket, vì named volume mới tạo thuộc về root.
- `make ops-smoke` tự bật `ops-worker` và `runner-fake`, xong thì dừng cả hai. **Không** thêm profile `ops-worker` vào bước `make up` của CI: `make engine-smoke` cố ý dừng `learning-worker` và Temporal, `ops-worker` mà đang chạy thì sẽ tạo yêu cầu duyệt lạ vào giữa các test khác.
- `test_a_stopped_worker_is_noticed_approved_and_back`: dừng `learning-worker`; approval xuất hiện trong **< 300 giây**; duyệt qua API như Hub; sự cố thành `restarted`; có một dòng `playbook_runs`; in ra thời gian phát hiện.
- `test_a_rejected_restart_leaves_the_worker_stopped`; teardown luôn bật lại worker.
- Thu history `health_check_v1`, `recover_v1_restarted`, `recover_v1_declined`; thêm `test_replay.py`.
- Máy ảo: diễn tập đủ vòng với stack staging và image thật như P6 Task 8, gồm **duyệt trong lúc đang deploy**, bảo trì, rollback về bản không có `ops`. Bảng kết quả vào `docs/notes/p7/task-10-acceptance.md`.

**Kiểm:** `make ops-smoke`; `make vm-check`; `make check`. Theo dõi thời gian job `stack` trên CI (trần 30 phút); vượt 25 phút thì tách `ops-smoke` thành job riêng và thêm vào `needs` của `check`.

### Task 11: Review và tài liệu
- [ ] `docs/runbooks/ops.md`: đọc sự cố, đổi whitelist, runner không trả lời, tắt khẩn cấp (`sudo systemctl disable --now hub-runner.socket`).
- [ ] Thêm vào `security-checklist.md`: quyền socket, `sudo -l -U hub-runner`, container `ops` không có Docker socket, `hub-runner` không SSH được.
- [ ] `docs/learn/p7.md`: sơ đồ, đoạn code quan trọng, "vì sao không để container cầm SSH key".
- [ ] `reviewer` và `/code-review high` cả nhánh; sửa mục nên sửa. Đo connection Postgres, ghi ADR-004.
- [ ] Commit `docs: document how ops recovers a service`. **Dừng**, Khánh đọc mục 2.1 và hỏi xong mới mở PR.

**Kiểm:** `make check`, `make smoke`, `make ops-smoke`, `make e2e`.

### Task 12: Lên VPS (từng bước hỏi Khánh)
- [ ] Trước khi merge: Khánh chạy `make staging-secrets`, commit file mã hoá. Thiếu nó thì VPS dừng ở bước kéo image, bản cũ vẫn chạy.
- [ ] Merge, CI đăng bản phát hành. Kiểm package `personal-hub-ops` đọc được khi không đăng nhập.
- [ ] `make server-apply`. Chạy trước hay sau khi bản mới lên đều được: thiếu runner thì `ops` chỉ báo `runner-unavailable`.
- [ ] Cấp scope `ops:read` cho user (mục 6), đăng nhập lại.
- [ ] **Nghiệm thu:** trên VPS `sudo docker stop personal-hub-staging-learning-worker-1`, bấm giờ → yêu cầu duyệt hiện trên Hub → Khánh duyệt → worker chạy lại → có sự cố trên Hub, `/var/lib/hub/restarts/`, và `journalctl`.
- [ ] Lặp lại với **từ chối**: worker vẫn dừng, không bị hỏi lại; điện thoại có tin `hub-watch`. Rồi bật lại bằng tay.
- [ ] Gửi một playbook ngoài whitelist vào socket thật bằng uid 10001 → `playbook-not-allowed`.
- [ ] Dừng Temporal khoảng 7 phút → điện thoại có tin; bật lại → có tin hết lỗi.
- [ ] Đo RAM sau 24 giờ, so với mục 2.6, ghi `docs/learn/harness.md`. Đóng phase.

Từng bước ghi vào `docs/notes/p7/task-12-vps.md` như bài học: làm gì, vì sao, kiểm thế nào, dễ sai.

---

## 6. Việc của Khánh

| Khi nào | Việc |
|---|---|
| Bây giờ | Chọn Q1–Q9; duyệt plan |
| 27/12/2026 sau 16:50 | Nhắn "đo RAM" ở phiên này, để điền A1 |
| Trước Task 0 | Merge P6 |
| Task 5, 10 | `make down` để nhường RAM cho máy ảo; tạo lại card mạng ảo nếu WSL vừa khởi động (`docs/runbooks/vm.md`, cần sudo) |
| Trước khi merge | `make staging-secrets`: cần khoá age riêng, Claude không đọc |
| Sau khi merge | Đặt package `personal-hub-ops` thành công khai nếu GitHub để riêng tư |
| Task 12 | `make server-apply` (gõ mật khẩu `ops`) |
| Task 12 | Trên VPS chạy lại `create-user` với **đủ** scope cũ (lệnh trong `deploy-staging.md`) cộng `--scope ops:read`. Lệnh này đặt lại mật khẩu bạn gõ và đăng xuất mọi phiên; 2FA giữ nguyên. Thiếu scope nào là mất scope đó |
| Task 12 | Bấm duyệt, bấm từ chối, xem tin trên điện thoại |

## 7. Rủi ro chính

- **Sửa `hub_deploy.py` đang chạy bằng root trên VPS.** Giữ thay đổi nhỏ (Task 7, 8), chạy lại toàn bộ test vòng thật, thử trên máy ảo trước.
- **`sudo` dưới systemd hardening** chưa thử được ở máy dev. Máy ảo ở Task 5 phải chứng minh trước khi làm Task 6.
- **`trading-worker` tự thoát khi Bybit không trả lời:** Docker bật lại liên tục, `ops` có thể xin duyệt một lần restart không giúp gì. Chấp nhận; `before: restarting` trong log cho biết đó là trường hợp này.
- **`ops` lỗi làm cả bản phát hành bị rollback**, vì nó không có label `optional`. Cố ý: bản có `ops` hỏng là bản hỏng.

## 8. Chỗ mâu thuẫn (Khánh duyệt 28/12/2026, spec v1.14; dòng RAM chờ số đo)

**Với spec**

| Chỗ | Spec ghi | Thực tế hoặc plan | Đề xuất |
|---|---|---|---|
| §5.2 | "ops chạy `ansible-runner` dưới một user riêng" | có thể hiểu là trong container; plan chạy ở host | ghi rõ "trên host, `ops` gửi yêu cầu qua Unix socket" |
| §5.2 | playbook vận hành gồm restart, backup/restore, rotate log | backup là systemd timer (P6), log do Docker tự xoay; P7 chỉ có restart | ghi whitelist của P7 là `restart_service` |
| §7 | `infra/ansible/`, `secrets/` | `deploy/ansible/`, `deploy/secrets/` | sửa cây thư mục |
| §8 | "API ×4 + worker ×4" | `core` không có worker: sau P7 là 4 API và 3 worker | sửa dòng RAM khi có số đo 24 giờ |
| §4, §9 | duyệt từ Hub hoặc Telegram | staging không chạy `telegram-bot`: chỉ duyệt được trên Hub | không sửa; tiêu chí P7 đã nói "trên Hub" với Khánh |

**Với code và tài liệu**

- `pyproject.toml` ghim `ansible-core` 2.22.1 cho máy dev, VPS phải dùng 2.21.7 (Q8). `ansible-lint` ở dev chạy trên bản mới hơn; test integration trên Python 3.12 bù phần này.
- `docs/runbooks/deploy-staging.md` vẫn ghi "Chưa bước nào ở đây chạy trên VPS thật", nhưng 26/12/2026 đã chạy. Thuộc P6, chưa sửa.
- ADR-018 ghi mọi cảnh báo đi qua Alertmanager. Staging không có Alertmanager; `hub-watch` nối tiếp cách `hub-backup-check` đã làm ở P6. ADR-023 ghi rõ ngoại lệ này.
