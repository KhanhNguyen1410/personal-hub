# Nhật ký tiến độ

> Mỗi phiên Claude Code **bắt đầu** bằng việc đọc file này và **kết thúc** bằng việc cập nhật nó (spec §11.5).
> Mục mới nhất đặt trên cùng.

## Trạng thái hiện tại

- **Phase:** P0 Nền móng, xong Task 1
- **Đang làm dở:** không có
- **Bước tiếp theo:** Task 2 (Opus), mở phiên mới trên `~/personal-hub` trong WSL
- **Đang bị chặn bởi:** không có. `gh` chưa cài trong WSL, cần trước Task 6

| Phase | Trạng thái | Plan |
|---|---|---|
| P0 Nền móng | 🟢 Plan đã duyệt | [plan-p0.md](plan-p0.md) |
| P1–P8 | ⚪ Chưa bắt đầu | – |

---

## Mẫu cho mỗi mục

```markdown
### YYYY-MM-DD · P0 / Task N: <tên>
- **Đã làm:**
- **File đã đổi:**
- **Lệnh để chạy / kiểm tra:**
- **Bằng chứng:** <output rút gọn, tối đa 10 dòng>
- **Câu hỏi mở:**
- **Bước tiếp theo:**

| Model | Số phiên | Số lần làm lại | Nguyên nhân làm lại | Sửa gì trong harness | Chạm hạn mức? |
|---|---|---|---|---|---|
| | | | thiếu context / sai quy ước / plan hoặc prompt mơ hồ / khác | | |
```

Cùng một lỗi xuất hiện lần thứ 2 thì phải sửa harness (CLAUDE.md, skill hoặc hook), không chỉ sửa code (§11.6).

---

## Nhật ký

### 2026-12-16 · P0 / Task 1: Monorepo (xong)
- **Đã làm:** chuyển repo sang WSL2 (`~/personal-hub`); uv workspace, ruff, mypy, pytest, Makefile, `ensure_env_file`, ADR-001 và 005, `learn/p0.md`. Khánh nhờ Claude viết luôn phần `TODO(human)`.
- **File đã đổi:** `pyproject.toml`, `uv.lock`, `.python-version`, `.env.example`, `Makefile`, `tools/hub_tools/`, `docs/`
- **Lệnh để chạy / kiểm tra:** `make setup lint types test`, `make test s=hub_tools` (trong WSL)
- **Bằng chứng:** `All checks passed!`; `Success: no issues found in 3 source files`; `3 passed`; `make test s=nope` báo `unknown package: nope` (exit 2); `.env` được git ignore.
- **Lệch so với plan:** chạy trong WSL thay vì PowerShell và Git Bash; dev group thêm `pydantic`, `hub-tools`; ruff thêm `src`; `make types` dùng `$(wildcard libs tools services)`; thêm test cho `main()`.
- **Câu hỏi mở:** không có
- **Bước tiếp theo:** Task 2

| Model | Số phiên | Số lần làm lại | Nguyên nhân làm lại | Sửa gì trong harness | Chạm hạn mức? |
|---|---|---|---|---|---|
| Sonnet | 1 | 1 | khác: Smart App Control chặn Python trên Windows | ADR-005, memory | Không |

### 2026-12-16 · P0 / Task 1: Monorepo (dở dang, bị chặn)
- **Đã làm:** đổi nhánh `main`, commit `docs/`, tạo `p0-foundation`; viết cấu hình workspace/ruff/mypy/pytest, package `hub_tools`, test `env_file`; `uv sync` chạy xong.
- **File đã đổi:** `.gitattributes`, `.gitignore`, `.python-version`, `pyproject.toml`, `uv.lock`, `tools/hub_tools/`
- **Lệnh để chạy / kiểm tra:** `uv run pytest tools/hub_tools`
- **Bằng chứng:** `Failed to query Python interpreter ... An Application Control policy has blocked this file. (os error 4551)`; event log CodeIntegrity 3077 ghi Smart App Control chặn `_socket.pyd`; `ruff.exe`, `pydantic_core`, `yaml` vẫn chạy.
- **Lệch so với plan (giữ khi làm tiếp):** dev group thêm `pydantic` (plugin `pydantic.mypy` cần) và `hub-tools` (để `uv sync` cài package). `make types` dùng `$(wildcard libs tools services)` vì chưa có `libs/`.
- **Câu hỏi mở:** dev trong WSL2 Ubuntu, hay tắt Smart App Control?
- **Bước tiếp theo:** chốt câu hỏi trên

### 2026-12-16 · P0 / Lập plan
- **Đã làm:** đọc spec v1.5, kiểm tra công cụ trên máy và version thư viện, viết plan P0 gồm Task 0 và 7 task code. Chưa viết code, chưa commit.
- **File đã đổi:** `docs/plan-p0.md` (mới), `docs/progress.md` (mới)
- **Lệnh để chạy / kiểm tra:** chưa có, đọc `docs/plan-p0.md`
- **Phát hiện:**
  - Máy thiếu `make` và `gh`; Docker Desktop đang tắt.
  - Cổng 5432 đang bị một Postgres cài sẵn trên Windows chiếm, nên dự án dùng 15432.
  - Các thư viện quan trọng ở §6 đều dùng được với Python 3.15.
  - `core.autocrlf=true`, cần `.gitattributes` để script chạy được trong container.
- **Quyết định của Khánh:** repo public; `git push` hỏi từng lần, chặn hẳn force push; các mục 🟡 theo đề xuất
- **Câu hỏi mở:** không có
- **Bước tiếp theo:** Task 0

| Model | Số phiên | Số lần làm lại | Nguyên nhân làm lại | Sửa gì trong harness | Chạm hạn mức? |
|---|---|---|---|---|---|
| Opus | 1 | 0 | – | – | Không |
