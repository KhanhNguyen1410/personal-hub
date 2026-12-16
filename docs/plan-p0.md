# P0 Nền móng Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: dùng `superpowers:executing-plans` để làm từng task (không dùng subagent-driven, vì spec §11.7b yêu cầu code ở phiên chính). Mỗi task một phiên. Các bước dùng checkbox (`- [ ]`).

> Trạng thái: **ĐÃ DUYỆT** (16/12/2026). Đang làm: xong Task 2.

**Goal:** Dựng monorepo có quality gate, CI, Postgres cách ly theo schema và harness Claude Code, để từ P1 chỉ còn viết service.

**Architecture:** uv workspace gồm `libs/hub_common` (code production dùng chung) và `tools/hub_tools` (công cụ dev). Mọi kiểm tra đi qua một lệnh `make check`, chạy giống hệt nhau ở máy Khánh và CI. Postgres chạy bằng Compose; một script idempotent tạo schema và role cho từng service.

**Tech Stack:** Python 3.15, uv, ruff, mypy, pytest, import-linter, coverage.py, testcontainers, SQLAlchemy 2 async + asyncpg, PostgreSQL 19, Docker Compose, GNU Make, pre-commit, GitHub Actions.

**Spec:** `docs/spec.md` v1.5: §9 (P0), §10.5–10.7, §11.5–11.7, §12.2.

## Global Constraints

- Python `>=3.15,<3.16`. Đã kiểm tra PyPI ngày 16/12/2026: `temporalio`, `asyncpg`, `argon2-cffi-bindings`, `pydantic-core`, `sqlalchemy`, `greenlet`, `mypy` đều có wheel dùng được cho 3.15, còn `pybit` là pure Python. Không cần bản dự phòng 3.14.
- Postgres image: `postgres:19.0-alpine`. Từ bản 18, volume phải mount tại `/var/lib/postgresql`, **không phải** `/var/lib/postgresql/data`.
- Coverage tối thiểu **85% cho `domain/`**, **70% cho toàn package**. CI chặn khi thấp hơn.
- Hàm ≤ 30 statement, độ phức tạp ≤ 10, tối đa 4 tham số.
- Không có `TODO`, `pass`, `NotImplementedError`, mock hay secret thật trong code production.
- Config qua env, tiền tố `HUB_`. `.env` không vào Git, `.env.example` luôn cập nhật.
- Mọi container có `mem_limit`. Cổng chỉ bind vào `127.0.0.1`.
- **Recipe trong Makefile là một lệnh đơn, không dùng cú pháp shell** (`&&`, `cp`, `test -f`, biến `$$X`). Việc cần logic thì viết vào `hub_tools`.
- **Môi trường dev là WSL2 Ubuntu**, repo ở `~/personal-hub` (ADR-005). Mọi lệnh trong plan chạy trong WSL; các yêu cầu "chạy từ PowerShell và Git Bash" bên dưới được thay bằng yêu cầu này.
- Comment học tập viết tiếng Việt: `# LEARN:`, `# WATCH:`, `# JAVA≈:`. Tên biến, hàm, test và commit message viết tiếng Anh.
- File text trong repo dùng LF (máy đang bật `core.autocrlf=true`).

## Review Focus

Năm tình huống spec ngầm đòi hỏi và dễ gây lỗi nhất. Mỗi dòng đã có test ở task sở hữu nó.

1. Volume Postgres đã có dữ liệu mà thêm service hoặc đổi mật khẩu: chạy lại provision phải cập nhật được, không lỗi, không mất dữ liệu (Task 5).
2. Mật khẩu DB chứa `'`, `@`, `/`, `:` vẫn phải tạo role và kết nối được (Task 4, 5).
3. Script bị checkout thành CRLF trên Windows thì container không khởi tạo được: phải bắt được bằng test (Task 5).
4. Docker chưa bật: test integration phải **fail**, không được skip rồi báo xanh (Task 5).
5. Package hoàn toàn chưa có test, hoặc report coverage rỗng: gate phải chặn, không được coi là đạt (Task 3).

## Quy trình mở và đóng mỗi task

**Mở:** phiên mới → đọc `docs/progress.md` và task tương ứng ở đây → chuyển sang model đề xuất.

**Đóng** (là một phần của tiêu chí xong ở *mọi* task):
1. Chạy lệnh kiểm tra của task, đọc output thật (`superpowers:verification-before-completion`).
2. Thêm một mục vào `docs/progress.md` theo mẫu, kèm output rút gọn làm bằng chứng.
3. Thêm khái niệm vừa dùng vào `docs/learn/p0.md`: đoạn code `file:dòng`, vì sao, lỗi thường gặp.
4. Tick checkbox trong file này, commit, rồi `/clear`.

## Tổng quan task

| # | Task | Model | Phụ thuộc |
|---|---|---|---|
| 0 | Chuẩn bị máy và GitHub | Khánh tự làm | – |
| 1 | Monorepo, uv, ruff, mypy, pytest, Makefile | Sonnet | 0 |
| 2 | Harness: CLAUDE.md, permissions, 3 subagent | Opus | 1 |
| 3 | Coverage gate, import-linter, `make check` | Sonnet | 1 |
| 4 | `hub_common.db`: settings và engine | Sonnet | 3 |
| 5 | Postgres: role và schema riêng, `make up`, smoke | Sonnet (Opus nếu fail 2 lần) | 4 |
| 6 | pre-commit, CI, chặn merge | Sonnet | 5 |
| 7 | Bài tập, tổng kết, review cuối phase | Sonnet viết, Opus review | 6 |

Haiku không giữ task nào, chỉ chạy qua `explorer` và `verifier` từ sau Task 2. Nội dung các ADR đã được quyết ngay trong plan này, nên Sonnet chỉ chép lại thành file.

## Cấu trúc file sau P0

```
CLAUDE.md  Makefile  pyproject.toml  uv.lock  .python-version
.gitignore  .gitattributes  .env.example  .importlinter  .pre-commit-config.yaml
.claude/settings.json   .claude/agents/{explorer,verifier,reviewer}.md
.github/workflows/ci.yml
libs/hub_common/   pyproject.toml  src/hub_common/{__init__.py,py.typed,db/}  tests/{unit,integration,smoke}/
tools/hub_tools/   pyproject.toml  src/hub_tools/{env_file.py,coverage_gate.py}  tests/unit/
deploy/compose/    compose.yaml  postgres/provision-db.sh
docs/  spec.md  plan-p0.md  progress.md  adr/{001,004,005}-*.md  learn/{p0,harness}.md
exercises/p0/
```

Thư mục `services/`, `web/`, `landing/`, `infra/`, `contracts/` **chưa tạo** ở P0 (YAGNI).

---

### Task 0: Chuẩn bị (Khánh làm bằng tay)

- [x] **Bước 1:** Cài `make` và GitHub CLI (máy đang thiếu cả hai), rồi mở lại terminal:

```powershell
winget install --id ezwinports.make
```
```powershell
winget install --id GitHub.cli
```

- [x] **Bước 2:** Đăng nhập GitHub: `gh auth login`.
- [x] **Bước 3:** Bật Docker Desktop (hiện đang tắt).
- [x] **Bước 4:** Chốt các câu hỏi 🔴 ở mục "Chỗ spec còn mơ hồ".

**Tiêu chí xong:** `make --version`, `gh auth status` và `docker info` đều chạy không lỗi.

---

### Task 1: Monorepo và bộ công cụ Python

**Model:** Sonnet. **Mục tiêu:** clone repo về, chạy `make setup` rồi `make lint types test` là được.

**Files:**
- Create: `pyproject.toml`, `.python-version`, `uv.lock`, `.gitignore`, `.gitattributes`, `.env.example`, `Makefile`
- Create: `tools/hub_tools/pyproject.toml`, `tools/hub_tools/src/hub_tools/{__init__.py,py.typed,env_file.py}`
- Create: `docs/adr/001-monorepo-uv.md`, `docs/adr/005-versions.md`, `docs/learn/p0.md`
- Test: `tools/hub_tools/tests/unit/test_env_file.py`

**Interfaces:**
- Produces: `hub_tools.env_file.ensure_env_file(example: Path, target: Path) -> bool` (True nếu vừa tạo file).
- Produces: make target `setup`, `lint`, `format`, `types`, `test`, `test-unit`; tham số `s=<package>`.

- [x] **Bước 1: Git.** Đổi nhánh `master` thành `main` (`git branch -m main`). Tạo `.gitattributes` có `* text=auto eol=lf` và `.gitignore` (gồm `.env`, `.venv/`, `.coverage*`, `coverage.json`, các cache, `.claude/settings.local.json`, `.claude/tmp/`). Commit cùng `docs/` lên `main`, rồi tạo nhánh `p0-foundation`. Mọi task P0 commit trên nhánh này.

- [x] **Bước 2: Workspace.** Root `pyproject.toml` là virtual workspace (`[tool.uv] package = false`), `members = ["libs/*", "tools/*"]`. Dev dependency group: `ruff`, `mypy`, `pytest`, `pytest-asyncio`, `pytest-cov`, `import-linter`, `testcontainers`, `pre-commit`, `pyyaml`, `types-PyYAML`. Version chính xác do `uv.lock` giữ. Package dùng layout `src/`.

- [x] **Bước 3: Cấu hình công cụ** trong root `pyproject.toml`:
  - ruff: `line-length = 100`, `target-version = "py315"`, `select = ["E","F","I","B","UP","SIM","C90","PL","N","RUF","PIE","PT","RET","ARG","DTZ","ASYNC","PERF","FURB","TRY","FBT","T20"]`. Giới hạn: `max-complexity = 10`, `max-args = 4`, `max-statements = 30`.
  - ruff ignore `RUF001`, `RUF002`, `RUF003`: các rule này bắt ký tự Unicode "dễ nhầm" và có thể báo sai trên comment tiếng Việt. Riêng `tests/**` ignore thêm `PLR2004`. `exclude = ["exercises"]`.
  - mypy: `strict = true` cho toàn repo, plugin `pydantic.mypy`, exclude `exercises`.
  - pytest: `testpaths = ["libs","tools"]`, `asyncio_mode = "auto"`, `addopts = "-q --tb=short --import-mode=importlib --strict-markers -m 'not smoke'"`, khai báo marker `integration` và `smoke`.

- [x] **Bước 4: Viết test trước**

```python
def test_creates_env_file_from_example(tmp_path: Path) -> None:
    example, target = tmp_path / ".env.example", tmp_path / ".env"
    example.write_text("HUB_DB_NAME=hub\n", encoding="utf-8")

    created = ensure_env_file(example, target)

    assert created is True
    assert target.read_text(encoding="utf-8") == "HUB_DB_NAME=hub\n"


def test_never_overwrites_existing_env_file(tmp_path: Path) -> None:
    example, target = tmp_path / ".env.example", tmp_path / ".env"
    example.write_text("new", encoding="utf-8")
    target.write_text("my-secret", encoding="utf-8")

    created = ensure_env_file(example, target)

    assert created is False
    assert target.read_text(encoding="utf-8") == "my-secret"
```

Chạy `uv run pytest tools/hub_tools`. Kỳ vọng: FAIL vì chưa có module `env_file`.

- [x] **Bước 5: Viết `ensure_env_file`** và `main() -> int` để gọi bằng `python -m hub_tools.env_file` (copy `.env.example` → `.env` ở thư mục hiện tại). Chạy lại test. Kỳ vọng: 2 passed.

- [x] **Bước 6: `.env.example`** (giá trị chỉ dùng cho dev local):

```dotenv
HUB_POSTGRES_PORT=15432
HUB_POSTGRES_SUPERUSER_PASSWORD=dev_superuser
HUB_DB_NAME=hub
HUB_DB_SERVICES=core learning trading ops
HUB_DB_PASSWORD_CORE=dev_core
HUB_DB_PASSWORD_LEARNING=dev_learning
HUB_DB_PASSWORD_TRADING=dev_trading
HUB_DB_PASSWORD_OPS=dev_ops
```

Dùng cổng 15432 vì cổng 5432 trên máy Khánh đang bị một Postgres cài sẵn chiếm.

- [x] **Bước 7: Makefile.** `help` là target mặc định.

| Target | Lệnh |
|---|---|
| `setup` | `uv sync`, rồi `uv run python -m hub_tools.env_file` (hai dòng recipe) |
| `lint` | `uv run ruff check --output-format=concise .`, rồi `uv run ruff format --check .` |
| `format` | `uv run ruff check --fix .`, rồi `uv run ruff format .` |
| `types` | `uv run mypy libs tools` |
| `test` | `uv run pytest $(TEST_PATHS)` |
| `test-unit` | `uv run pytest -m "not integration and not smoke" $(TEST_PATHS)` |

`TEST_PATHS` rỗng khi không truyền `s`. Khi có `s` thì lấy `$(wildcard libs/$(s) tools/$(s) services/$(s))`, không thấy thì `$(error unknown package: $(s))`. Dùng hàm của make nên không phụ thuộc shell.

- [x] **Bước 8: ADR** theo mẫu Bối cảnh / Quyết định / Hệ quả / Phương án đã loại.
  - **001:** monorepo + uv workspace, một `uv.lock` chung, layout `src/`. Loại: multi-repo (đổi `contracts` phải sửa nhiều repo), Poetry (không có workspace gốc).
  - **005:** Python 3.15 và Postgres 19 theo quy tắc "bản ổn định mới nhất mà thư viện hỗ trợ" (§6). `asyncpg` hỗ trợ Postgres tới 19, Temporal hỗ trợ từ 12 trở lên. Frontend dự kiến cho P1, đo ngày 16/12/2026: React 19.3, Vite 8.4, TypeScript 7.0, TanStack Query 5.108, TanStack Router 1.171, Vitest 5.1; chốt bằng lockfile ở P1.

- [x] **Bước 9: Commit** `chore: bootstrap uv monorepo with lint, types and tests`.

**Lệnh kiểm tra:** `make setup`, `make lint`, `make types`, `make test`, `make test s=hub_tools`, `make test s=nope`. Chạy `make test` từ **cả** PowerShell và Git Bash.

**Tiêu chí xong:** năm lệnh đầu exit 0; `s=nope` báo `unknown package: nope`; kết quả giống nhau ở cả hai shell; `.env` không hiện trong `git status`.

---

### Task 2: Harness Claude Code ban đầu

**Model:** Opus (nội dung CLAUDE.md và checklist review ảnh hưởng mọi phiên sau). **Mục tiêu:** phiên mới tự biết quy ước, bị chặn ở lệnh nguy hiểm, và giao được việc cho 3 subagent.

**Files:**
- Create: `CLAUDE.md`, `.claude/settings.json`, `.claude/agents/{explorer,verifier,reviewer}.md`, `docs/learn/harness.md`
- Test: `tools/hub_tools/tests/unit/test_harness.py`

**Interfaces:**
- Consumes: các make target của Task 1.
- Produces: agent tên `explorer`, `verifier`, `reviewer`; file trao đổi `.claude/tmp/review.diff`.

- [x] **Bước 1: Viết test trước** (đọc file thật trong repo, parse frontmatter bằng `yaml.safe_load`):

```python
EXPECTED_AGENTS = {
    "explorer": ("haiku", {"Read", "Grep", "Glob"}),
    "verifier": ("haiku", {"Read", "Bash"}),
    "reviewer": ("opus", {"Read", "Grep", "Glob"}),
}
REQUIRED_DENY = {"Read(./.env)", "Read(./secrets/**)", "Bash(rm -rf *)", "Bash(git push *--force*)"}


def test_root_claude_md_stays_within_80_lines() -> None:
    assert len((REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()) <= 80


@pytest.mark.parametrize("name", EXPECTED_AGENTS)
def test_agent_has_expected_model_and_tools(name: str) -> None:
    model, tools = EXPECTED_AGENTS[name]
    frontmatter = load_frontmatter(REPO_ROOT / f".claude/agents/{name}.md")
    assert frontmatter["name"] == name
    assert frontmatter["model"] == model
    assert {tool.strip() for tool in frontmatter["tools"].split(",")} == tools


def test_settings_deny_dangerous_actions() -> None:
    permissions = load_settings()["permissions"]
    assert set(permissions["deny"]) >= REQUIRED_DENY
    assert {"Bash(git push *)", "Bash(powershell.exe *)"} <= set(permissions["ask"])
```

Chạy `make test s=hub_tools`. Kỳ vọng: FAIL vì thiếu file.

- [x] **Bước 2: `CLAUDE.md`** (≤ 80 dòng), đúng các mục sau, mỗi mục là gạch đầu dòng ngắn:
  1. **Dự án:** một câu mô tả; `docs/spec.md` là nguồn sự thật, code mâu thuẫn với spec thì hỏi Khánh, không tự sửa spec.
  2. **Mở và đóng phiên:** đọc `docs/progress.md` trước, cập nhật nó trước khi dừng.
  3. **Lệnh:** bảng các make target; nói rõ chỉ dùng `make`.
  4. **Kiến trúc:** `adapters → application → domain`; port là `Protocol`; chỉ `bootstrap.py` tạo object cụ thể.
  5. **Code:** 8–10 quy tắc dễ vi phạm nhất ở §10.6–10.7 (Decimal cho tiền, datetime có tz, Pydantic chỉ ở ranh giới, không class `Manager/Helper/Utils`...), phần còn lại trỏ về spec.
  6. **Test:** TDD, tên test mô tả hành vi, không skip khi thiếu Docker.
  7. **Định nghĩa xong:** tóm tắt §10.5, bắt buộc có bằng chứng chạy được.
  8. **Comment học tập:** ba loại, viết tiếng Việt.
  9. **Model & token:** bảng model §11.7a rút gọn; 7 thói quen §11.7c; khi nào gọi agent nào; code chính không giao cho subagent.
  10. **Windows:** recipe make không dùng cú pháp shell; LF; cổng Postgres 15432.

- [x] **Bước 3: `.claude/settings.json`**
  - `model`: `"sonnet"`.
  - `enabledPlugins`: `superpowers`, `code-review`, `frontend-design`, cùng hậu tố `@claude-plugins-official`, giá trị `true`. *(Đã bỏ ở bước 6: plugin sync từ tài khoản, bản này báo `plugin-not-installed`.)*
  - `permissions.allow`: từng make target an toàn (`Bash(make lint *)`, `Bash(make types *)`, `Bash(make test *)`, `Bash(make test-unit *)`, `Bash(make format *)`, `Bash(make setup *)`, `Bash(make imports *)`, `Bash(make check *)`, `Bash(make up *)`, `Bash(make down *)`, `Bash(make smoke *)`, `Bash(make db-provision *)`), `Bash(uv run pytest *)`, `Bash(git status *)`, `Bash(git diff *)`, `Bash(git log *)`, `Bash(git add *)`, `Bash(git commit *)`, `Bash(docker compose ps *)`, `Bash(docker compose logs *)`. **Không** dùng `Bash(make *)`, vì sau này sẽ gồm cả lệnh deploy.
  - `permissions.ask`: `Bash(git push *)`, `Bash(gh pr *)`, `Bash(make db-reset *)`, `Bash(uv add *)`, và `Bash(powershell.exe *)`, `Bash(pwsh.exe *)`, `Bash(cmd.exe *)` (thay cho các rule `PowerShell(...)`, vì tool đó không tồn tại trong WSL; Khánh chốt 16/12/2026).
  - `permissions.deny`: bốn rule trong `REQUIRED_DENY`, cộng `Edit(./secrets/**)`, `Bash(rm -fr *)`, `Bash(git push -f*)`, `Bash(git push * -f*)`, `Bash(git push * +*)`, `Bash(git reset --hard *)`, `Bash(git clean *)`, `Bash(*inventories/prod*)`.
  - Thứ tự xét là deny → ask → allow. Rule chỉ khớp theo chuỗi lệnh nên là **lan can, không phải ranh giới bảo mật**; ghi điều này vào `harness.md`.

- [x] **Bước 4: Ba agent.** Frontmatter đúng như test, phần thân:
  - `explorer`: chỉ tìm và đọc; trả về danh sách `file:dòng` kèm tóm tắt, tổng ≤ 15 dòng; không đề xuất sửa.
  - `verifier`: thêm `permissionMode: dontAsk` để lệnh nằm ngoài allowlist bị từ chối thay vì hỏi. Chỉ chạy `make lint`, `make types`, `make imports`, `make test`, `make check`, `make smoke`. Trả về `PASS` hoặc từng lỗi gồm `file:dòng`, thông báo, tên test. Không sửa code, không dán toàn bộ output.
  - `reviewer`: đọc `.claude/tmp/review.diff` trước, vì agent này không có Bash để tự chạy `git diff`. Checklist 5 nhóm: đúng spec · bảo mật (secret, quyền DB, input) · SOLID và Clean Code §10.6 · Pythonic §10.7 · test (hành vi, trường hợp lỗi, không mock thừa). Mỗi phát hiện có mức (chặn merge / nên sửa / gợi ý), `file:dòng`, lý do.

- [x] **Bước 5:** Chạy `make test s=hub_tools`. Kỳ vọng: PASS.

- [x] **Bước 6: Thử thật trong phiên mới**, ghi kết quả vào `harness.md`:
  - Nhờ đọc `.env` → bị chặn. Đọc `.env.example` → được.
  - Nhờ chạy `git push --dry-run` → phải hỏi.
  - Gọi `explorer` tìm nơi định nghĩa `ensure_env_file` → trả lời ≤ 15 dòng.
  - Gọi `verifier` chạy `make test` → trả lời rút gọn. Nhờ nó chạy một lệnh ngoài danh sách → bị từ chối. Nếu không bị từ chối (chế độ của phiên chính có thể lấn át `dontAsk`) thì ghi lại và chuyển thành việc cho hook ở P1.
  - Mỗi skill superpowers chỉ hiện một lần. Nếu bị trùng với plugin đã cài ở tài khoản thì bỏ `enabledPlugins`.

- [x] **Bước 7: Commit** `chore: add initial Claude Code harness`.

**Lệnh kiểm tra:** `make lint`, `make types`, `make test s=hub_tools`, cùng các phép thử ở bước 6.

**Tiêu chí xong:** test xanh; mọi phép thử ở bước 6 đã ghi kết quả thật; `harness.md` có mục P0 (thành phần, vì sao, điều không hiệu quả).

---

### Task 3: Coverage gate, import-linter, `make check`

**Model:** Sonnet. **Mục tiêu:** một lệnh duy nhất quyết định code có đủ tốt để merge. Cần tự viết gate vì `fail_under` của coverage.py chỉ có một ngưỡng, còn spec cần hai.

**Files:**
- Create: `tools/hub_tools/src/hub_tools/coverage_gate.py`, `.importlinter`
- Create: `libs/hub_common/pyproject.toml`, `libs/hub_common/src/hub_common/{__init__.py,py.typed}`
- Modify: `pyproject.toml` (cấu hình coverage), `Makefile`
- Test: `tools/hub_tools/tests/unit/test_coverage_gate.py`

**Interfaces** (dataclass đều `frozen=True, slots=True, kw_only=True`):
- `FileCoverage(path: PurePosixPath, covered: int, total: int)`: cộng cả line và branch.
- `Violation(scope: str, covered: int, total: int, minimum: int)`: `scope` là `"trading"` hoặc `"trading/domain"`.
- `load_report(report: Path) -> list[FileCoverage]`, raise `CoverageReportError` khi thiếu file, sai định dạng hoặc không có file nào.
- `find_violations(files: Iterable[FileCoverage]) -> list[Violation]`
- `main(argv: Sequence[str]) -> int`: 0 đạt, 1 vi phạm, 2 lỗi report.
- Hằng số: `DOMAIN_MINIMUM: Final = 85`, `PACKAGE_MINIMUM: Final = 70`.

- [ ] **Bước 1: Viết test trước** (`file_coverage(path, covered, total)` là builder trong file test):

```python
def test_passes_when_both_thresholds_are_met_exactly() -> None:
    files = [
        file_coverage("services/trading/src/trading/domain/risk.py", 85, 100),
        file_coverage("services/trading/src/trading/adapters/db.py", 55, 100),
    ]
    assert find_violations(files) == []


def test_reports_domain_below_85_even_when_package_is_above_70() -> None:
    files = [
        file_coverage("services/trading/src/trading/domain/risk.py", 84, 100),
        file_coverage("services/trading/src/trading/adapters/db.py", 100, 100),
    ]
    assert [v.scope for v in find_violations(files)] == ["trading/domain"]


def test_one_package_cannot_hide_behind_another() -> None:
    files = [
        file_coverage("libs/hub_common/src/hub_common/db/engine.py", 1000, 1000),
        file_coverage("services/ops/src/ops/adapters/http.py", 69, 100),
    ]
    assert [v.scope for v in find_violations(files)] == ["ops"]


def test_reports_package_that_has_no_tests_at_all() -> None:
    files = [file_coverage("services/ops/src/ops/adapters/http.py", 0, 10)]
    assert [v.scope for v in find_violations(files)] == ["ops"]


def test_ignores_files_without_executable_statements() -> None:
    assert find_violations([file_coverage("libs/x/src/x/__init__.py", 0, 0)]) == []
```

Thêm các test cho phần đọc file và CLI:
  - `test_load_report_normalizes_windows_paths`: key `libs\\a\\src\\a\\m.py` cho ra `PurePosixPath("libs/a/src/a/m.py")`.
  - `test_load_report_adds_branches_to_lines`: `covered_lines=8, num_statements=10, covered_branches=1, num_branches=4` cho ra `covered=9, total=14`.
  - `test_main_returns_2_when_report_is_missing` và `test_main_returns_2_when_report_has_no_files`.
  - `test_main_returns_1_and_names_the_failing_scope`: kiểm tra stdout có `trading/domain`, `84`, `85`.

Chạy `make test s=hub_tools`. Kỳ vọng: FAIL vì chưa có module.

- [ ] **Bước 2: Viết `coverage_gate.py`.** Tên package là phần ngay sau `src/`; file nằm ngoài `src/` thì bỏ qua. So sánh bằng số nguyên `covered * 100 < minimum * total` để không dính sai số float ở đúng ngưỡng. In ra bằng `sys.stdout.write` (ruff `T20` cấm `print`). Chạy lại test. Kỳ vọng: PASS.

- [ ] **Bước 3: Cấu hình coverage:** `branch = true`, `relative_files = true`, `source = ["libs", "tools"]`, omit `*/tests/*`. Kiểm tra bằng tay: tạo tạm một file chưa có test trong `hub_common`, xác nhận nó **xuất hiện** trong `coverage.json` với 0%, rồi xoá.

- [ ] **Bước 4: import-linter.** `.importlinter` có `root_packages = hub_common, hub_tools` và một contract `independence` giữa hai package: code production không được import công cụ dev. Contract 4 lớp (`adapters → application → domain`) thêm cùng service đầu tiên ở P1, vì chưa có package nào để kiểm tra. Thử thật: thêm tạm `import hub_tools` vào `hub_common`, chạy `make imports`, kỳ vọng `BROKEN`, rồi hoàn tác.

- [ ] **Bước 5: Make target mới**
  - `imports`: `uv run lint-imports`
  - `coverage`: `uv run pytest --cov --cov-report=json:coverage.json --cov-report=`, rồi `uv run python -m hub_tools.coverage_gate coverage.json`
  - `check`: phụ thuộc `lint types imports coverage`

- [ ] **Bước 6: Commit** `feat: enforce coverage and import boundaries in make check`.

**Lệnh kiểm tra:** `make check`.

**Tiêu chí xong:** `make check` exit 0; đã thấy gate và import-linter **đỏ thật** ở bước 3–4 và ghi output vào `progress.md`.

---

### Task 4: `hub_common.db`

**Model:** Sonnet. **Mục tiêu:** mọi service mở kết nối theo cùng một cách, với pool nằm trong ngân sách.

**Files:**
- Create: `libs/hub_common/src/hub_common/db/{__init__.py,settings.py,engine.py}`
- Modify: `libs/hub_common/pyproject.toml` (thêm `sqlalchemy[asyncio]`, `asyncpg`, `pydantic-settings`)
- Test: `libs/hub_common/tests/unit/test_db_settings.py`

**Interfaces** (export qua `__all__` của `hub_common.db`):
- `DatabaseSettings(BaseSettings)`: `env_prefix="HUB_DB_"`, `frozen=True`. Field: `host: str`, `port: int = 5432`, `name: str`, `user: str`, `password: SecretStr`, `pool_size: int = 5`, `max_overflow: int = 2`, `connect_timeout_seconds: float = 5.0`. Property `url -> sqlalchemy.URL` với driver `postgresql+asyncpg`.
- `create_database_engine(settings: DatabaseSettings) -> AsyncEngine`, bật `pool_pre_ping`.

- [ ] **Bước 1: Viết test trước**

```python
def test_reads_settings_from_prefixed_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUB_DB_HOST", "db")
    monkeypatch.setenv("HUB_DB_NAME", "hub")
    monkeypatch.setenv("HUB_DB_USER", "core_svc")
    monkeypatch.setenv("HUB_DB_PASSWORD", "pw")

    settings = DatabaseSettings()

    assert (settings.host, settings.port, settings.user) == ("db", 5432, "core_svc")


def test_url_survives_special_characters_in_password() -> None:
    url = make_settings(password="p@ss/w:rd'").url
    assert make_url(url.render_as_string(hide_password=False)).password == "p@ss/w:rd'"


def test_password_is_not_leaked_by_repr() -> None:
    settings = make_settings(password="top-secret")
    assert "top-secret" not in repr(settings)
    assert "top-secret" not in str(settings.url)


async def test_engine_uses_configured_pool_size() -> None:
    engine = create_database_engine(make_settings(pool_size=3))
    assert engine.pool.size() == 3
    await engine.dispose()
```

Thêm `test_missing_required_setting_raises_validation_error`. Chạy `make test s=hub_common`. Kỳ vọng: FAIL vì chưa có `hub_common.db`.

- [ ] **Bước 2: Viết code.** Dùng `URL.create(...)`, không ghép chuỗi. Đánh dấu `# JAVA≈:` so với `@ConfigurationProperties` và HikariCP, `# WATCH:` về mật khẩu lọt ra log. Chạy lại test. Kỳ vọng: PASS.

- [ ] **Bước 3: Commit** `feat(hub-common): add database settings and engine factory`.

**Lệnh kiểm tra:** `make test s=hub_common`, `make check`.

**Tiêu chí xong:** cả hai exit 0. Phần kết nối thật được chứng minh ở Task 5.

---

### Task 5: Postgres với role riêng cho từng schema

**Model:** Sonnet; fail 2 lần thì chuyển Opus (§11.7c). **Mục tiêu:** `make up` chạy Postgres, và role của service này **không** đụng được dữ liệu service khác.

**Files:**
- Create: `deploy/compose/compose.yaml`, `deploy/compose/postgres/provision-db.sh`, `docs/adr/004-shared-postgres.md`
- Modify: `Makefile`
- Test: `libs/hub_common/tests/integration/{conftest.py,test_db_isolation.py}`, `libs/hub_common/tests/smoke/test_compose_postgres.py`

**Interfaces:**
- Consumes: `DatabaseSettings`, `create_database_engine` (Task 4).
- Produces: với mỗi `<svc>` trong `HUB_DB_SERVICES`: schema `<svc>`, role `<svc>_svc`, mật khẩu từ `HUB_DB_PASSWORD_<SVC>`.
- Produces: make target `up [profile=...]`, `down`, `db-provision`, `db-reset`, `smoke`.

- [ ] **Bước 1: `compose.yaml`.** `name: personal-hub`, service `postgres`:
  - Image `postgres:19.0-alpine`, `mem_limit: 512m`, lệnh thêm `-c max_connections=150`.
  - Port `127.0.0.1:${HUB_POSTGRES_PORT}:5432`, volume đặt tên `postgres_data:/var/lib/postgresql`.
  - Superuser là `postgres`, `POSTGRES_DB` lấy từ `HUB_DB_NAME`. Truyền `HUB_DB_SERVICES` và từng `HUB_DB_PASSWORD_*` theo dạng `${VAR:?}` để thiếu biến là báo lỗi ngay.
  - Mount script (read-only) vào hai chỗ: `/docker-entrypoint-initdb.d/10-provision-db.sh` và `/usr/local/bin/provision-db.sh`.
  - Healthcheck `pg_isready -h 127.0.0.1 -U postgres`. Phải có `-h`, vì lúc init Postgres chỉ nghe Unix socket; thiếu `-h` sẽ báo healthy quá sớm.
  - Không gắn `profiles`: Postgres là nền nên luôn chạy. Service từ P1 mới gắn profile theo tên.

- [ ] **Bước 2: Viết test integration trước.** Fixture scope session dùng testcontainers, **đọc tên image từ `compose.yaml`** và mount đúng script thật, để test không lệch với môi trường chạy. Superuser và tên DB đặt giống compose (`postgres`, `hub`). Đặt mật khẩu `core` là `p@ss/w:rd'`. Fixture chờ đến khi `core_svc` đăng nhập được, tối đa 30 giây. `connect_as(service)` trả về engine tạo bằng `create_database_engine`. Không bắt lỗi "Docker không chạy" để skip.

```python
async def test_service_role_owns_its_schema(connect_as: ConnectAs) -> None:
    async with connect_as("core").begin() as conn:
        await conn.execute(text("CREATE TABLE own_table (id int)"))
        schema = await conn.scalar(
            text("SELECT schemaname FROM pg_tables WHERE tablename = 'own_table'")
        )
    assert schema == "core"


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM core.private_data",
        "INSERT INTO core.private_data VALUES (1)",
        "CREATE TABLE core.intruder (id int)",
        "CREATE TABLE public.intruder (id int)",
        "CREATE SCHEMA intruder",
    ],
)
async def test_service_role_cannot_leave_its_schema(
    connect_as: ConnectAs, core_private_data: None, statement: str
) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"):
        async with connect_as("learning").begin() as conn:
            await conn.execute(text(statement))
```

Thêm các test:
  - `test_every_configured_service_can_log_in` (parametrize cả 4 service).
  - `test_service_roles_have_no_admin_attributes`: `rolsuper`, `rolcreatedb`, `rolcreaterole`, `rolbypassrls` đều false.
  - `test_reprovisioning_keeps_data_and_rotates_password`: trong một container riêng, ghi dữ liệu, chạy lại script với mật khẩu `ops` mới, xác nhận dữ liệu còn nguyên, mật khẩu mới dùng được và mật khẩu cũ bị từ chối.
  - `test_reprovisioning_adds_new_service`: chạy lại với `HUB_DB_SERVICES` có thêm `studio`, xác nhận `studio_svc` đăng nhập được.
  - `test_provision_fails_when_a_password_is_missing`: exit code khác 0, stderr có tên biến thiếu.
  - `test_provision_script_has_unix_line_endings`: `b"\r" not in script.read_bytes()`.

Chạy `make test s=hub_common`. Kỳ vọng: FAIL vì chưa có script.

- [ ] **Bước 3: `provision-db.sh`.** `set -euo pipefail`, lặp qua `$HUB_DB_SERVICES`. Với mỗi service, kiểm tra biến mật khẩu tồn tại, rồi gọi `psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"` với `svc`, `role`, `password_var` truyền qua `-v`. SQL cốt lõi:

```sql
\getenv password :password_var
SELECT format('CREATE ROLE %I LOGIN', :'role')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'role') \gexec
ALTER ROLE :"role" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'password';
CREATE SCHEMA IF NOT EXISTS :"svc" AUTHORIZATION :"role";
GRANT CONNECT ON DATABASE :"DBNAME" TO :"role";
ALTER ROLE :"role" IN DATABASE :"DBNAME" SET search_path = :"svc";
```

Chạy một lần trước vòng lặp: `REVOKE ALL ON DATABASE ... FROM PUBLIC` và `REVOKE ALL ON SCHEMA public FROM PUBLIC`. Dùng `\getenv` để mật khẩu không hiện trong danh sách process, `:'x'` và `:"x"` để psql tự quote. Nếu `\getenv` không nhận tên biến dạng nội suy thì export mật khẩu sang một biến tên cố định trước khi gọi `psql`.
Đặt quyền chạy trong Git: `git update-index --chmod=+x`. Chạy lại test. Kỳ vọng: PASS.

- [ ] **Bước 4: Make target.** `COMPOSE := docker compose --env-file .env -f deploy/compose/compose.yaml`

| Target | Lệnh |
|---|---|
| `up` | `$(COMPOSE) $(if $(profile),--profile $(profile)) up -d --wait` |
| `down` | `$(COMPOSE) down` (giữ dữ liệu) |
| `db-provision` | `$(COMPOSE) up -d --wait postgres`, rồi `$(COMPOSE) exec -T postgres bash provision-db.sh` |
| `db-reset` | `$(COMPOSE) down --volumes` (xoá dữ liệu, nằm trong `ask`) |
| `smoke` | `uv run pytest -m smoke` |

`provision-db.sh` gọi bằng tên trần, không có `/` ở đầu, để Git Bash không tự đổi thành đường dẫn Windows. `up` phải chạy trong `db-provision` để container nhận biến môi trường mới.

- [ ] **Bước 5: Smoke test** trên Compose đang chạy, đọc `.env` bằng `pydantic-settings`: cả 4 role đăng nhập được, và `learning_svc` bị từ chối khi `CREATE TABLE core.x`. Postgres chưa chạy thì test fail.

- [ ] **Bước 6: ADR-004.** Một DB `hub`, mỗi service một schema và một role là chủ schema. Ở P0, role này dùng cho cả app lẫn migration; tách role migration khi lên production (xem lại ở P6). Temporal dùng database và role riêng, thêm ở P3. Ngân sách kết nối: 8 process × (5 + 2) = 56, dự trù Temporal 40, còn lại cho admin và giám sát, `max_connections = 150`. Đo lại ở P3. Loại: mỗi service một container Postgres (tốn RAM), một role chung (mất cách ly).

- [ ] **Bước 7: Commit** `feat: provision isolated postgres schemas per service`.

**Lệnh kiểm tra:** `make check`, `make up`, `make smoke`, `make db-provision`, `make down`, `make up`, `make smoke`.

**Tiêu chí xong:** mọi lệnh exit 0; dữ liệu còn sau `down` rồi `up`; tắt Docker Desktop rồi chạy `make test s=hub_common` thì **fail**, không skip; chạy được từ cả PowerShell và Git Bash.

---

### Task 6: pre-commit, CI và chặn merge

**Model:** Sonnet. **Mục tiêu:** code kém không vào được `main`.

**Files:**
- Create: `.pre-commit-config.yaml`, `.github/workflows/ci.yml`
- Modify: `Makefile` (`setup` thêm dòng `uv run pre-commit install`)

**Interfaces:** Produces: job CI tên `check`, là tên dùng trong ruleset.

- [ ] **Bước 1: pre-commit.** Hook local `uv run ruff check --fix --force-exclude` và `uv run ruff format --force-exclude` (`language: system`, để version luôn theo `uv.lock`; `--force-exclude` vì pre-commit truyền thẳng tên file, thiếu nó ruff sẽ quét cả `exercises/`). Hook ngoài: `gitleaks` v8.30.1; `pre-commit-hooks` v6.0.0 gồm `check-yaml`, `check-toml`, `end-of-file-fixer`, `trailing-whitespace`, `check-added-large-files`, `check-merge-conflict`. Không đưa mypy và test vào hook, để commit vẫn nhanh.
  Thử: commit một file có lỗi format → bị chặn. Trong thư mục tạm, cho gitleaks quét một private key giả → bị báo.

- [ ] **Bước 2: `ci.yml`.** Trigger `pull_request` và `push` vào `main`; `permissions: contents: read`; `concurrency` huỷ lần chạy cũ; một job `check` trên `ubuntu-latest`, `timeout-minutes: 15`:
  1. `actions/checkout@v7.0.1`
  2. `astral-sh/setup-uv@v10.4.2`, bật cache
  3. `uv sync --locked` (lockfile lệch thì fail)
  4. `uv run pre-commit run --all-files`
  5. `make check`
  6. `uv run python -m hub_tools.env_file`, `make up`, `make smoke`

- [ ] **Bước 3: Đưa lên GitHub** (cần Khánh đồng ý trước khi push). Tạo repo `personal-hub` theo mức công khai đã chốt ở Q1, push `main` và `p0-foundation`, mở PR. Kỳ vọng: job `check` xanh.

- [ ] **Bước 4: Ruleset cho `main`:** bắt buộc PR, bắt buộc status check `check`, cấm force push, cấm xoá. Không bắt buộc approval, vì repo chỉ có một người và không ai tự duyệt PR của mình được.

- [ ] **Bước 5: Chứng minh CI chặn thật.** Tạo nhánh `demo/coverage-red` từ `p0-foundation`, thêm vào `hub_common` một module đủ nhiều dòng chưa test để package tụt dưới 70%, mở PR vào `main`. Kỳ vọng: `check` đỏ, log có `hub_common` và ngưỡng `70`, nút merge bị khoá. Lưu link vào `progress.md`, rồi đóng PR và xoá nhánh.

- [ ] **Bước 6: Commit** `ci: run quality gate on pull requests`.

**Lệnh kiểm tra:** `uv run pre-commit run --all-files`, `make check`, `gh pr checks`.

**Tiêu chí xong:** PR P0 xanh; có link PR demo bị đỏ vì coverage và không merge được.

---

### Task 7: Bài tập, tổng kết và review cuối phase

**Model:** Sonnet viết, Opus review qua `reviewer`. **Mục tiêu:** Khánh tự kiểm tra được mình đã hiểu P0, và phase được đóng đúng quy định.

**Files:**
- Create: `exercises/p0/README.md`, `exercises/p0/01_domain_threshold/`, `02_new_service_schema/`, `03_illegal_import/`, `04_find_the_bug/` (mỗi bài có `README.md` và `test_*.py`)
- Modify: `Makefile`, `docs/learn/p0.md`, `docs/learn/harness.md`, `docs/progress.md`

**Interfaces:** Produces: `make exercise n=01`, chạy `uv run pytest exercises/p0/01_*` (tìm thư mục bằng `$(wildcard)`).

- [ ] **Bước 1: Bốn bài tập.** Mỗi README có: bối cảnh, yêu cầu, gợi ý (ẩn trong `<details>`), khái niệm cần đọc lại. Test phải fail **đúng lý do** trước khi giải.
  1. **Ngưỡng riêng cho `application/`:** thêm mức 75% vào coverage gate. Luyện dataclass và hàm thuần.
  2. **Thêm schema `studio`:** sửa `.env.example` và `compose.yaml`, rồi `make db-provision`. Luyện provision idempotent.
  3. **Import sai chiều:** một package mẫu có `domain` import `adapters`. Sửa bằng `Protocol`. Luyện DIP trước khi vào P1.
  4. **Tìm bug:** trên nhánh `exercise/p0-04`, một bản sao của script provision để lộ dữ liệu giữa các service. Tìm và sửa, không xem diff.

- [ ] **Bước 2:** Giải thử từng bài trên nhánh tạm để chắc là giải được, rồi bỏ lời giải. Xác nhận `make check` **không** chạy `exercises/`.

- [ ] **Bước 3: Hoàn thiện `learn/p0.md`:** sơ đồ luồng `make check` → CI → merge; 5–10 đoạn code quan trọng nhất kèm `file:dòng`; khái niệm Python mới (workspace, `src/` layout, `Protocol`, fixture, `SecretStr`, async engine) so với Maven/Spring; lỗi thường gặp; thứ tự nên đọc.

- [ ] **Bước 4: Tổng kết harness (§11.7d)** trong `harness.md`: việc nào tốn nhất, đã chỉnh gì, lần sau làm khác thế nào, số liệu lấy từ `progress.md`.

- [ ] **Bước 5: Review.** Ghi `git diff main...p0-foundation` ra `.claude/tmp/review.diff`, gọi `reviewer`, sửa mọi phát hiện mức "chặn merge", rồi chạy `/code-review`.

- [ ] **Bước 6:** Commit `docs: close out P0 with learning notes and exercises`, chờ CI xanh, Khánh merge PR.

**Lệnh kiểm tra:** `make check`; `make exercise n=01` đến `n=04` (đều đỏ, đúng lý do); `gh pr checks`.

**Tiêu chí xong:** toàn bộ bảng dưới đây được tick, có bằng chứng trong `progress.md`.

## Nghiệm thu P0 (đối chiếu spec §9)

- [ ] `make check` xanh (Task 3)
- [ ] CI chạy trên PR và chặn khi coverage thấp, có link PR đỏ (Task 6)
- [ ] `make up` chạy Postgres với role riêng cho từng schema (Task 5)
- [ ] CLAUDE.md ≤ 80 dòng, permissions, 3 subagent, plugin (Task 2)
- [ ] ADR-001, 005 (Task 1), ADR-004 (Task 5)
- [ ] `docs/learn/p0.md`, `docs/learn/harness.md`, `exercises/p0/` (Task 7)

---

## Chỗ spec còn mơ hồ cho P0

Khánh đã chốt toàn bộ ngày 16/12/2026: Q1 và Q2 như ghi trong bảng, các mục 🟡 theo đề xuất.

| # | Chỗ mơ hồ | Đề xuất |
|---|---|---|
| ✅ Q1 (Task 6) | Repo public hay private? Spec đòi "CI chặn merge", nhưng GitHub Free chỉ cho ruleset / branch protection ở repo **public** (private cần gói Pro). | **Đã chốt: public.** Có chặn merge thật, và thành portfolio cho landing. Đổi lại, spec và chiến lược trading sẽ công khai. Nếu chọn private gói Free thì CI chỉ báo đỏ chứ không khoá nút merge, và tiêu chí nghiệm thu phải hạ theo. |
| ✅ Q2 (Task 2) | §11.6 ghi `git push` trong nhóm "cho phép / chặn" nhưng không nói rõ chặn hẳn hay hỏi. | **Đã chốt: hỏi từng lần** (`ask`), chặn hẳn force push. Chặn hẳn mọi push thì Claude không mở PR được. |
| 🟡 3 | §7 không có chỗ cho công cụ dev như coverage gate. | Thêm `tools/hub_tools/`. Nếu đồng ý, Khánh cập nhật §7. |
| 🟡 4 | §7 vẽ `libs/hub_common/auth/`, còn §10.7 đòi layout `src/`. | Theo §10.7: `libs/hub_common/src/hub_common/auth/`. |
| 🟡 5 | "85% cho `domain/`", nhưng P0 chưa có `domain/` nào. | Gate viết và test đủ hai ngưỡng ngay, ngưỡng domain tự có hiệu lực từ P1. |
| 🟡 6 | §10.6 đòi import-linter 4 lớp, nhưng P0 chưa có service. | P0 chỉ có contract giữa `hub_common` và `hub_tools`, contract 4 lớp vào cùng `core` ở P1. |
| 🟡 7 | "Compose profiles (Postgres)": Postgres có thuộc profile nào không? | Không, Postgres luôn chạy. `profile=` chọn service từ P1. |
| 🟡 8 | Role "cho từng schema" là những schema nào? | Bốn schema ở §3: `core`, `learning`, `trading`, `ops`. Thêm `studio` sau bằng env. |
| 🟡 9 | §12.2 không nói migration dùng role nào. | Dùng chung role của service ở P0, xem lại ở P6 (ADR-004). |
| 🟡 10 | Skill `code-conventions` có ở §10.6 nhưng §11.6 xếp skill vào P1–P3. | Làm ở P1, khi đã có use case và adapter thật làm ví dụ. P0 để quy tắc chính trong CLAUDE.md. |
| 🟡 11 | `verifier` "chỉ `make lint/test/smoke`", nhưng danh sách `tools` của subagent không phải chỗ giới hạn theo từng lệnh. | Prompt + `dontAsk` + allowlist của dự án. Nếu thử thấy chưa đủ thì thêm hook ở P1. |
| 🟡 12 | §6 ghi "mypy/pyright". | Chọn **mypy**, vì §10.6 đã ghi `mypy --strict`; bật strict cho cả repo. |
| 🟡 13 | §13 ghi `/superpowers:write-plan`. | Tên hiện tại là `superpowers:writing-plans`. Khánh sửa spec khi tiện. |
