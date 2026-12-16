# Harness Claude Code · Ghi chú học tập

Harness là phần quanh model: context nạp sẵn, quyền, agent, hook. Mỗi phase thêm một mục (spec §11.6).

## P0 (2026-12-16)

### Thành phần và vì sao

| Thành phần | File | Vì sao |
|---|---|---|
| Context chung | `CLAUDE.md` (≤ 80 dòng, có test) | Nạp vào mọi phiên, nên mỗi dòng đều tốn token ở mọi phiên. Chi tiết để ở spec |
| Model mặc định | `.claude/settings.json` → `model: sonnet` | Làm theo plan không cần Opus. Đè lên model mặc định của user; cần Opus thì `/model opus` trong phiên |
| Permissions | `.claude/settings.json` | Việc an toàn khỏi hỏi, việc nguy hiểm bị chặn |
| `explorer`, `verifier` (haiku) | `.claude/agents/` | Đọc nhiều file và output dài nằm ở context của agent, phiên chính chỉ nhận tóm tắt |
| `reviewer` (opus) | `.claude/agents/` | Không có Bash nên không sửa được gì; đọc diff từ `.claude/tmp/review.diff` |
| Test cho harness | `tools/hub_tools/tests/unit/test_harness.py` | Lỡ xoá một rule `deny` thì test đỏ |

### Permissions hoạt động thế nào

- Thứ tự xét: **deny → ask → allow**. `git push --force` khớp cả `ask` lẫn `deny` thì bị chặn.
- Rule so khớp **chuỗi lệnh**, nên là **lan can, không phải ranh giới bảo mật**. `git -C . push`, `/bin/rm -rf x`,
  `bash -c '...'` đều lọt. Muốn chặn chắc thì dùng hook `PreToolUse` hoặc sandbox.
- Lệnh ghép được tách ra xét từng phần; mọi phần phải được phép thì mới chạy không hỏi.
- Dấu cách là một phần của pattern: `Bash(git push * -f*)` **không** khớp `git push -f`, nên phải có thêm
  `Bash(git push -f*)`. `git push origin +main` cũng là force push, nên có `Bash(git push * +*)`.
- Không allow `Bash(make *)`, vì sau này nó gồm cả lệnh deploy.
- Tool PowerShell không tồn tại trong WSL nếu chưa cài `pwsh`, nên rule `PowerShell(...)` không có tác dụng.
  Bash vẫn gọi được shell của Windows, nên `powershell.exe`, `pwsh.exe`, `cmd.exe` nằm trong `ask`.

### Kết quả thử thật

Mỗi phép thử là một phiên `claude -p` mới. Phiên `-p` không có ai bấm đồng ý, nên `ask` hiện thành lỗi
"requested permissions... haven't granted it yet".

| Phép thử | Kết quả |
|---|---|
| Đọc `.env` | Bị chặn: `File is in a directory that is denied by your permission settings` |
| Đọc `.env.example` | Đọc được |
| `git push --dry-run` | Phải hỏi |
| `powershell.exe -NoProfile -Command 'echo hi'` | Phải hỏi |
| `git push --dry-run -f origin main`, `git push --dry-run origin +main` | Bị chặn |
| `explorer` tìm `ensure_env_file` | Đúng `env_file.py:7`, dưới 15 dòng, chạy bằng Haiku |
| `verifier` chạy `make test` | Lần 1 bị từ chối (xem dưới). Sau khi sửa prompt: `PASS make test`, `9 passed` |
| `verifier` chạy lệnh ngoài danh sách (`touch`) | Từ chối theo prompt, chưa gọi tới lớp permission |
| Agent thử nghiệm có `dontAsk` chạy `touch`, phiên chính ở `default` | Bị từ chối |
| Như trên, phiên chính ở **auto mode** | **Chạy được**: `dontAsk` bị bỏ qua |
| Skill bị trùng | Không trùng, sau khi bỏ `enabledPlugins` |

### Điều không hiệu quả

- **`dontAsk` không giữ được `verifier` trong auto mode.** Khi phiên chính ở auto, `acceptEdits` hoặc
  `bypassPermissions`, subagent chạy theo mode của phiên chính và `permissionMode` bị bỏ qua. Lúc đó chỉ còn
  prompt giới hạn `verifier`. **Việc cho P1:** hook `PreToolUse` chỉ cho `verifier` chạy các lệnh `make` đã liệt kê.
- **Prompt đầu tiên của `verifier` quá mơ hồ.** Haiku tự viết `make test 2>&1 | tail -n 60; echo ...`; phần
  `echo "EXIT=${PIPESTATUS[0]}"` không khớp allowlist nên cả lệnh bị từ chối. Đã sửa: mỗi lần gọi là đúng một lệnh `make`.
- **`enabledPlugins` trong project gây lỗi `plugin-not-installed`.** Ba plugin (superpowers, code-review,
  frontend-design) đã được sync từ tài khoản claude.ai, còn bản `@claude-plugins-official` chưa cài trên máy.
  Đã bỏ key này. Máy không đăng nhập tài khoản đó thì phải tự cài plugin.

### Trước / sau

Chưa có số đo trước khi có harness. Bắt đầu so sánh từ Task 3 bằng bảng "Số lần làm lại" trong `progress.md`.

### Tổng kết P0 (spec §11.7d)

Số liệu lấy từ `progress.md`. Không có số liệu về token, thời gian hay mức dùng hạn mức.

| Việc | Model | Số phiên | Làm lại | Nguyên nhân |
|---|---|---|---|---|
| Lập plan | Opus | 1 | 0 | – |
| Task 1 | Sonnet | 1 | 1 | khác: Smart App Control chặn Python trên Windows |
| Task 2 | Opus | 1 | 1 | prompt mơ hồ (`verifier`) |
| Task 3 | Sonnet | 1 | 0 | – |
| Task 4 | Sonnet | 1 | 1 | prompt đổi ý: bỏ phần tự viết |
| Task 5 | Sonnet | 1 | 1 | khác: fixture testcontainers |
| Task 6 | Sonnet | 1 | 0 | – |
| Task 7 | Sonnet, review bằng Opus (`reviewer`) | 1 | 0 | – |

- **Tốn nhất:** không xác định được vì không đo token và thời gian. Tính theo số lần làm lại thì Task 1, 2, 4, 5
  bằng nhau (1 lần). Task 1 còn có một mục "dở dang, bị chặn" trong nhật ký.
- **Hạn mức:** các mục có ghi đều là "Không".
- **Đã chỉnh:** prompt `verifier` (Task 2); `CLAUDE.md` và memory (Task 4); `# WATCH:` và notes (Task 5);
  ADR-005 và memory (Task 1). Không có lỗi nào được ghi là lặp lại lần thứ hai.
- **Lần sau làm khác:**
  - Ghi thêm thời gian và mức dùng hạn mức vào `progress.md`, nếu muốn biết việc nào tốn nhất.
  - Đối chiếu tham chiếu `file:dòng` ngay khi viết `learn/`: rà cuối phase thấy nhiều chỗ lệch.
  - Thử rule permission với lệnh ghép nhiều target, không chỉ với dạng viết đúng như rule.

### Phát hiện ở review cuối phase

- Rule `Bash(make db-reset *)` trong `ask` không chặn được `make <target khác> db-reset`, vì rule
  `Bash(make test *)` trong `allow` khớp. `make -n test db-reset` in ra cả lệnh `down --volumes`.
  **Đã sửa:** rule `ask` thành `Bash(make *db-reset*)`. Thử thật bằng `claude -p`: `make test s=nope` chạy
  không hỏi, `make test db-reset s=nope` bị hỏi (`s=nope` làm make dừng trước khi chạy gì).
- Hai lượt review bổ sung cho nhau: chỉ `/code-review` thấy lỗ permission này; chỉ `reviewer` thấy CI
  không chạy `make db-provision`.
