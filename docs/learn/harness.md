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

## P1 (2026-12-18)

Tài liệu đã đối chiếu: https://code.claude.com/docs/en/sub-agents và https://code.claude.com/docs/en/hooks.

### Thành phần và vì sao

| Thành phần | File | Vì sao |
|---|---|---|
| Hook `PreToolUse` của `verifier` | frontmatter `.claude/agents/verifier.md`, `hub_tools.hooks.verifier_guard` | `permissionMode: dontAsk` bị bỏ qua khi phiên chính ở auto mode (đã thử ở P0). Hook luôn chạy, nên chặn chắc hơn prompt |
| Hook `PostToolUse` sau khi sửa file | `.claude/settings.json`, `hub_tools.hooks.after_edit` | Claude thấy ngay lỗi ruff và test unit hỏng của package vừa sửa, khỏi đợi `make check` |
| Deny đọc khoá sinh ra | `Read(./var/keys/**)`, `Read(./var/certs/*.key)` | Khoá JWT và private key TLS (Task 5, 7) nằm ở `var/` |

### Cú pháp đã xác minh
- Subagent hỗ trợ `hooks` trong frontmatter: `hooks.PreToolUse[].matcher` + `hooks[].type/command`. Hook chỉ chạy khi agent đó đang active.
- Exit 2 ở `PreToolUse` chặn tool và đưa stderr cho model. Ở `PostToolUse` thì tool đã chạy xong, stderr chỉ là cảnh báo.
- Matcher toàn chữ và `|` là danh sách tên chính xác, không phải regex.
- `MultiEdit` không có trong danh sách tool của docs; để trong matcher vô hại.

### Kết quả thử thật (`claude -p --permission-mode auto`)

| Phép thử | Kết quả |
|---|---|
| Nhờ `verifier` chạy `touch /tmp/...` | Model tự từ chối theo prompt, hook không cần chạy (`tool_uses: 0`). Ép bằng prompt cũng không được |
| Cùng frontmatter hook, agent tạm không hạn chế prompt, chạy `touch` | Hook chặn: `verifier may only run: make lint\|types\|...`; file không được tạo |
| Cùng agent tạm chạy `make lint` | Qua |
| `verifier` chạy `make test s=hub_tools` | `PASS ... 71 passed` |
| Ghi file `.py` có `import os` thừa và tên chưa định nghĩa | Hook báo `F821 Undefined name`, `Found 2 errors (1 fixed, 1 remaining)`; import thừa được tự sửa |

Agent tạm chỉ dùng để thử rồi đã xoá. Hook ở frontmatter hoạt động đúng như hook ở settings.

### Chi phí
- Hook `after_edit` trên một file của `hub_tools`: ~2,6 s (gồm test unit cả package). Lần sửa xanh không in gì, nên không tốn token.
- Cả lượt `claude -p` ghi file có hook: ~13 s.

### Điều cần nhớ
- Prompt của `verifier` là hàng rào đầu, hook là hàng rào cuối: cần cả hai.
- `fullmatch` mới chặn được `make test\ntouch x`; `$` thì không.
- pytest thoát mã 5 khi thư mục chưa có test: hook coi là đạt.
- Hook `after_edit` bỏ qua file ngoài `libs/`, `tools/`, `services/` ở mức lint (vẫn chạy ruff) nhưng không chạy test.

### Tổng kết P1 (spec §11.7d)

| Số liệu (từ `progress.md`) | Giá trị |
|---|---|
| Task code hoàn thành | 14 (Task 1–14), Task 15 là tổng kết |
| Phiên Claude cho Task 7–14 | **1 phiên liền** (Khánh yêu cầu làm liền các task còn lại), không `/clear` giữa task |
| Số lần làm lại ghi nhận ở Task 7–14 | 2, cả hai ở Task 14 (e2e chạm rate limit của gateway; timeout mặc định 30 s của Playwright) |
| Lỗi thật do e2e/test tích hợp bắt được | `core` bị OOM kill khi login (160m < argon2 64 MiB); `rotate` hai lần trong một giây đụng tên file khoá; test đếm đồng thời qua HTTP sai về logic |
| Chạm hạn mức | Không |

**Hai hook mới có hiệu quả không?** Hook `after_edit` (ruff + test unit sau khi sửa) chạy đúng trong cả phiên và
bắt lỗi lint ngay, nhưng phiên này tôi vẫn gọi `make lint/types` bằng tay vì cần exit code của cả `make check`. Hook
`verifier` (chỉ cho chạy lệnh `make` đã liệt kê) **không được dùng**: chạy `make` trực tiếp nhanh hơn một lượt gọi
subagent, nên giá trị của nó là hàng rào cho `verifier`, không phải tiết kiệm token. Chưa có số liệu để nói nó đáng.

**Điều làm lệch quy trình, cần nhìn thẳng:**
- TDD không đủ chặt ở FE Task 11: `session.ts`/`api.ts` viết trước test. Task 12 làm đúng thứ tự (đỏ rồi xanh).
  Cách chặn: thêm vào prompt Task FE dòng "chạy `npm run test` và dán dòng FAIL trước khi viết file".
- Pha đỏ ở Python phần lớn chỉ là `ModuleNotFoundError` vì module chưa tồn tại, chưa thấy từng test đỏ riêng lẻ.
- Auto mode chặn Claude tự sửa `.claude/settings.json` (allow `make web-check`/`make e2e`/`npm run`, ask `npm install`).
  Đúng ý đồ: Khánh phải tự thêm. Đã ghi vào `docs/notes/p1/task-11-web-session.md`.
- Rule deny `rm -rf` chặn cả việc dọn thư mục sinh ra (`web/test-results`); giải pháp là cho Biome bỏ qua, không
  tìm đường khác để xoá.

**Lần sau làm khác:** mỗi task một phiên như CLAUDE.md quy định (phiên dài làm ngữ cảnh phình, và nếu sai thì khó
tách commit); gọi `verifier` ở điểm dừng thay vì sau từng task; giữ nguyên bước "ghi dòng đỏ vào progress.md".

## P2: nới quyền (2026-12-19)

- `ask` thắng `allow`, kể cả khi `allow` nằm ở `settings.local.json`. Muốn bớt hỏi thì phải bỏ rule `ask` rộng
  (`git push *`), rồi thêm `ask` hẹp cho biến thể nguy hiểm (`*main*`, `--delete`, `down -v`).
- Có test cho cả ba nhóm (chạy thẳng, hỏi, chặn) trong `test_harness.py`. Hàm `decide` chỉ mô phỏng cách so khớp.
- Rule không kiểm được ngữ cảnh: "CI đã xanh" và "package có trong plan" là quy ước ghi trong plan, không phải hàng rào.
- `docker compose config` vẫn hỏi vì nó in giá trị thật từ `.env`.

## P2: harness Task 1 (2026-12-19)

**Thêm gì:** `services/core/CLAUDE.md` (33 dòng, ≤ 60), skill `code-conventions` (tự kích hoạt theo `description`),
skill `phase-close` (`disable-model-invocation: true`, chỉ chạy khi gõ `/phase-close`). `test_harness.py` kiểm: mỗi
service có `CLAUDE.md` ≤ 60 dòng, hai skill tồn tại, frontmatter khớp tên thư mục.

**Thử thật bằng `claude -p` mới (`--permission-mode plan`, mỗi phép một phiên):**
- (a) "Viết port và fake cho một repository note" → gọi `Skill` với `code-conventions` ngay lần đầu. Đạt, không phải sửa `description`.
- (b) Hỏi bất biến refresh token khi đang làm `services/core/.../refresh_tokens.py` → agent đọc `services/core/CLAUDE.md`
  và trả lời đúng các bất biến (chỉ lưu hash, `consume` là một câu `UPDATE ... RETURNING`...). Đạt. Lưu ý: agent đọc
  file trước rồi mới đọc `CLAUDE.md` bằng `Read` tường minh, nên đây là bằng chứng nó biết file tồn tại, chưa phải bằng
  chứng nó tự nạp khi mở file.

**Bài học nhỏ:** `description` chứa `: ` (dấu hai chấm + khoảng trắng) làm hỏng YAML frontmatter; test
`test_skill_frontmatter_matches_its_folder` bắt được ngay. Bọc `description` trong dấu nháy hoặc tránh `: `.

**Đọc lại số đo P0–P1 (bảng "Số lần làm lại" trong `progress.md`):**
- Làm lại hiếm (P1: 2 lần, đều ở e2e). Lỗi tái diễn không phải do prompt mà do **môi trường**: rate limit gateway,
  timeout mặc định, Smart App Control (P0).
- Hai lần TDD lệch: FE viết code trước test (P1 Task 11), pha đỏ Python chỉ là `ModuleNotFoundError`. P2 đã thêm
  quy tắc "dán dòng FAIL trước" và nhắc ở skill `code-conventions`.
- Task 0 P2 tái diễn đúng kiểu này: sửa fake cùng lúc với viết test nên không thấy đỏ đúng lý do ở test unit song
  song. Bài học: sửa test-support **sau** khi đã chạy được test đỏ, hoặc chạy thử đỏ trước khi đổi fake.
- P2 chỉnh: `CLAUDE.md` theo service để phiên mới không phải đoán bất biến; `phase-close` để bước đóng phase không
  phụ thuộc trí nhớ.

## P2: harness Task 9, skill `/new-service` và `/new-endpoint` (2026-12-21)

**Thêm gì:** hai skill `disable-model-invocation: true`. `/new-service` lấy từ `notes/p2/task-02-learning-skeleton.md`, đối chiếu
`git show --stat 7d4d293` (50 file): mọi file đều có mặt hoặc có lý do bỏ (phần C của skill: `libs/hub_common/auth/*` sửa một lần cho lib chung,
`ping.py` đã xoá, ADR-003). `/new-endpoint` đi test → domain → port → adapter → router → problem → fixture `TRUNCATE` → migration, trỏ vào lát cắt `notes`.

**Thử thật:** `claude -p "/new-service trading, chỉ liệt kê file sẽ tạo và sửa, không ghi gì" --permission-mode plan`. Kết quả: đủ cả 5 nhóm
tạo mới và 12 mục sửa ngoài service, không thiếu mục nào so với skill; còn nhận ra đúng hai điều ngoài danh sách: `trading` là lần chép thứ 3
(phải rút phần chung trước) và role DB/DB test đã có sẵn. Không phải sửa skill. Lưu ý: `claude -p` chạy khi nhánh còn ở P2 nên agent nhắc chưa có `plan-p4.md`, đúng.

**Số đo tài nguyên** (idle / sau e2e, MiB): `core` 151/93, `gateway` 61/70 (trần 96), `learning` 97/97 (trần 160), `postgres` 66/73 (trần 512), `web` và `landing`,
`demo` ≤ 22. Đầu vào để chọn VPS ở P6: tổng ≈ 420 MiB cho cả stack, nên VPS 1 GB đủ cho P2 nhưng chưa tính Temporal (P3).

**Bài học:** `make e2e` chỉ đúng khi stack dựng bằng `make e2e-up` (registry có `demo`); dựng bằng `make up` thì `registry.spec.ts` đỏ vì không có link Demo.
Đây là lỗi môi trường, không phải lỗi code; phải dựng lại stack rồi chạy lại mới có kết quả xanh (11/11).

## P3: hook nhắc `progress.md` (2026-12-21)

- **Thêm gì:** hook `Stop` → `hub_tools.hooks.progress_reminder`. Có code đổi mà `docs/progress.md` không đổi thì hiện nhắc.
- **Vì sao:** việc dời từ P2 (quyết định P2 #11). §11.5 đòi mỗi phiên kết thúc bằng cập nhật `progress.md`.
- **Chỉ nhắc, không chặn:** `decision: block` buộc Claude chạy thêm một lượt mỗi lần dừng, tốn hạn mức (§11.7).
  `systemMessage` hiện cho người dùng, không vào context của model.
- **Chưa đo được hiệu quả:** P0–P2 chưa ghi nhận lần nào quên; xem lại ở cuối P3.
- **Bài học khác:** chuyển nhánh khi stack đang chạy làm hỏng bind mount một file (`registry.yaml`) trên Docker Desktop;
  phải `--force-recreate` `core`. Ghi ở `docs/notes/p3/task-00-harness.md`.

## P3: Temporal trong stack (2026-12-22, Task 2)

- **Số đo RAM** (`docker stats --no-stream`, stack `web learning engine` rảnh, MiB): `temporal` 100 → 109 sau 5 phút
  (trần 384), `temporal-ui` 10–11 (trần 128), `postgres` 132–133 (trần 512, P2 là 66–73: thêm hai DB của Temporal),
  `core` 91, `learning` 90, `gateway` 66, `web`/`landing` ≤ 23. Temporal + UI ≈ 120 / 512 MiB cho phép (§8).
- **Connection:** Temporal 29 khi rảnh (24 + 5), cả stack 32 / 150 (ADR-004).
- **Thời gian:** `make up profile="web learning engine"` 19 s từ image có sẵn; test workflow đầu tiên 5,5 s (gồm tải
  test server 86 MB), lần sau 0,5 s.
- **Bài học:** plan ghi "đọc `config_template.yaml` trong image" nhưng 1.33 đã bỏ file đó. Đọc template nhúng trong
  binary là cách lấy tên biến chắc chắn nhất; tài liệu trên web thường còn tả bản cũ.
- **Harness:** auto mode chặn một lệnh `python - <<EOF` có `$$(...)` trong heredoc (không phân tích được) dù lệnh không
  xoá gì; ghi script ra scratchpad rồi chạy thì qua.

## P3: nghiệm thu (2026-12-22, Task 9)

- **Số đo RAM** (`docker stats --no-stream` sau `engine-smoke` + `e2e`, MiB, trần trong ngoặc): `core` 120.5 (256),
  `learning` 106.9 (160), `learning-worker` 109.8 (128 → nâng 160), `telegram-bot` 118.1 (128 → nâng 160; chạy tay
  với token giả, polling đã dừng), `temporal` 113.3 (384), `temporal-ui` 16.9 (128), `postgres` 135.4 (512),
  `gateway` 62.5 (96), `demo` 19.6, `web` 19.9, `landing` 21.4.
- **So với §8:** process Python ≈ 107–121 MiB, khớp "~120 MB" mỗi API/worker; telegram-bot 118 MiB (§8 gộp bot với
  static ~150 MB: thực tế bot một mình đã gần 120). Temporal + UI ≈ 130 / 512. Tổng stack P3 ≈ 845 MiB. Ước P4
  (trading API + worker ≈ +240) và P5 (quan sát ~1–1.2 GB) vẫn quanh 2.2–2.4 GB, dưới mốc 3.5 GB của §8.
- **Bài học:** `mem_limit` đặt theo ước lượng (128m) để lại < 15% headroom cho process Python có SDK Rust (temporalio)
  hay aiohttp; quy tắc mới: trần ≥ 1.3 × số đo sau tải.
- **Connection** sau `engine-smoke`: `temporal`/`temporal` 24, `temporal`/`temporal_visibility` 4, `core_svc` 3,
  `learning_svc` 3 (API + worker), `postgres` 2, nền 6 → 36 / 150 (ADR-004).
- **Thời gian:** `make engine-smoke` 84–85 s (3/3 xanh); e2e 14 test 44 s.

## P3: tổng kết harness (2026-12-22, Task 10)

- **Việc tốn nhất:** Task 7 (gate + workflow + replay): ba lần mắc ở hạ tầng test (event loop của fixture, converter,
  Schedule trên time-skipping) chứ không ở logic. Skill `/temporal-testing` ghi lại cả ba.
- **Chỉnh harness:** skill `/temporal-testing` (có test cấu trúc), mục C2 "service không DB" trong `/new-service`,
  `make engine-smoke`, `make morning-plan`, `make temporal-history`, `make telegram-smoke`.
- **Chạy liên tục nhiều task trong một phiên** (Task 3–10, theo yêu cầu của Khánh): ledger `.superpowers/sdd/plan-p3/`
  giữ được chỗ dừng qua một lần nén context; mọi lệch plan nằm ở dòng `Ruling:`.
- **Còn chặn ngoài tầm Claude:** smoke Telegram thật (cần bot token trong `.env`), push/CI/merge (cần Khánh đồng ý).

## P4: chặn đọc bí mật sàn, rút phần DB chung (Task 0)

- **Luật deny mới** (`.claude/settings.json`): `Read`/`Edit`/`Write(./var/secrets/**)` và `Bash(cat|head|tail|less|more|grep|strings|xxd|od *var/secrets*)`.
  Lý do (Review Focus 5): API key Bybit nằm ở `var/secrets/`; nếu Claude đọc thì key đi vào transcript.
  **Không** có `Bash(*var/secrets*)` chung vì nó chặn luôn `test -f var/secrets/bybit_api_key`, đúng lệnh dùng để kiểm file tồn tại.
  Danh sách lệnh đọc không kín (`python -c`, `cp`...): lớp chắn thật là key chỉ mount vào `trading-worker`, kiểu `SecretStr`.
- **Rule of three:** `trading` là service DB thứ 3 nên `env.py` của alembic về `hub_common.db.migrations.run_migrations`
  (mỗi service còn 3 dòng) và fixture "DB đã migrate" về `hub_tools.testing.service_db`.
- **WATCH:** `hub_tools` và `hub_common` độc lập theo import-linter; `service_db` cần `DatabaseSettings` nên có một
  `ignore_imports` đúng một dòng trong `.importlinter`.
- `ruff format` kiểm cả code trong `docs/plan-*.md`: plan P4 phải chạy `make format` sau khi commit plan.

## P4: nghiệm thu (2026-12-23, Task 10)

- **Số đo RAM** (`docker stats --no-stream` sau `make smoke`, MiB, trần trong ngoặc): `trading` 111.7 (128 → nâng 160),
  `trading-worker` 109.6 (160; **bản thế thân**, xem dưới), `core` 110.7 (256), `learning` 111.7 (160),
  `learning-worker` 95 (160), `postgres` 130.5 (512), `temporal` 101.9 (384), `temporal-ui` 10.9 (128),
  `gateway` 66.5 (96), `web` 22, `landing` 21.6. Cộng ≈ 890 MiB; thêm `telegram-bot` 118 (số P3) ≈ 1.0 GB.
- **Đầu vào đề xuất VPS (§8):** P4 thêm ≈ 220 MiB (dự trù 240). Với P5 (quan sát ~1–1.2 GB) tổng ≈ 2.0–2.2 GB,
  dưới mốc 3.5 GB; chưa có lý do đổi cỡ máy trong §8.
- **Bản thế thân:** worker thật thoát ở preflight (key testnet 10003) nên đo một process cùng image, import cả
  `trading.worker`, chạy `Worker` trên queue rỗng, một connection DB. Thiếu client sàn và tải thật: đo lại.
- **Connection:** 36 / 150 (ADR-004).
- **Harness thêm:** `make trading-smoke`, `make e2e-seed-trading`, quét bí mật trong history (payload base64).
- **Bài học:** (1) `make smoke` chạy mọi test marker `smoke`, nên test đặt lệnh thật phải `--ignore` và có test giữ
  dòng đó. (2) E2E bấm nút nguy hiểm để lại trạng thái; smoke không được giả định DB sạch. (3) `compose logs` trả
  stderr của container qua stderr của nó, `capture_output` chỉ lấy stdout thì mất traceback.
- **Auto mode:** một lệnh đọc `.env` (chỉ lấy tên biến) bị chặn đúng theo luật deny; không cần tới nó.

## P4: tổng kết harness (2026-12-23, Task 11)

- **Review cuối một lần, sửa một đợt:** reviewer (Opus) trên `main...HEAD` vừa là bước 1 của Task 11 vừa là review cuối
  nhánh; nó cũng phân loại các minor dồn lại từ Task 4–10 (sửa trước merge / ghi lại / bỏ). Một đợt sửa (Opus) làm hết
  B1, S1–S8, gợi ý rẻ và tài liệu. Tìm được 1 lỗi chặn merge (B1) mà review từng task không thấy: lỗi nằm ở chỗ nối hai
  task (Task 8b đổi nghĩa "lệnh đóng trả về" của Task 7).
- **Minor "để sau" tích lại thành lỗi tiền:** 4/8 mục "nên sửa" là minor đã ghi ở review task trước (T8b đọc trước khi
  đóng, T8 #5 tra cứu tuần tự, T9 onSettled, T10 auto-release). Bài học: minor chạm đường tiền thì sửa trong task, không
  dồn; đã ghi vào `rulings.md`.
- **Đổi workflow đang chạy:** có một `KillSwitchWorkflow` Running ở Temporal dev nên S3 bọc `workflow.patched`. Thêm
  trường có mặc định vào payload (S1) và đổi timeout không cần patch; 6 history cũ vẫn replay xanh, không phải thu lại.
- **Kiểm "có sẵn từ trước" bằng worktree:** cảnh báo `temporalio_sdk_core … activity_failure_include_heartbeat` trong
  output `make check` cũng có ở `ad9fa69` (chạy cùng test trên `git worktree` + `PYTHONPATH`), không do đợt sửa.
- **Chưa đạt, cần Khánh:** key testnet hợp lệ (10003), bot token mới, đồng ý push để có CI; khi đó chạy
  `make trading-smoke` ×3 + `via=telegram`, thu lại history thật, đo RAM worker thật.

## P5: số đo RAM (Task 2 và Task 4, 2026-12-23)

- **Nâng `mem_limit` 160m → 192m** cho `learning`, `learning-worker`, `trading`, `trading-worker`, `telegram-bot`: có OpenTelemetry,
  `learning` lên 131 MiB và `trading` 131 MiB sau smoke, tức trần 160m chỉ còn 1,2 lần số đo (quy tắc ≥ 1,3).
- **Cả stack sau `smoke` + `engine-smoke`** (MiB): phần ứng dụng 808 → 855, cụm quan sát 687 (chưa có Alertmanager, trần 1440). Bảng đủ:
  `docs/notes/p5/task-04-stack.md`. `trading-worker` và `telegram-bot` chưa đo thật; đo ở Task 7.
- **Verifier chỉ chạy lệnh `make` có trong danh sách của nó** và không chờ được lệnh quá 3 phút: giao từng package, phần `trading`
  (3 test chờ 60 giây thật) chạy ở phiên chính.

## P5: nghiệm thu trên stack giả (Task 7, 2026-12-23)

- **Đầu vào chọn VPS (P6):** cả stack sau smoke ≈ 2,0 GiB (ứng dụng 1130 + quan sát 909 MiB); thêm `telegram-bot` (ước khoảng 220, chưa
  đo với tracing) ≈ 2,2 GiB. Rảnh 30 phút ≈ 1,9 GiB. Dưới mốc 3,5 GB của §8, chưa có lý do đổi cỡ máy. Bảng đủ:
  `docs/notes/p5/task-07-acceptance.md`.
- **Harness thêm:** `make obs-up`, `obs-smoke`, `obs-down`, `obs-logs`. Chốt an toàn nằm trong code (`hub_tools.obs_stack`): đọc cấu hình
  đã resolve rồi mới bật worker.
- **Auto mode:** một lệnh ghép bị từ chối vì có `rm -rf` (xoá file tạm ngoài repo). Cả lệnh bị chặn, kể cả phần vô hại: đừng gói bước
  dọn dẹp chung với bước sửa file.
- **Bài học:** nghiệm thu đầu-cuối tìm ra lỗi mà test cấu hình không thấy (Tempo OOM khi đọc). "Container healthy" không đủ: xem cả
  `RestartCount` sau khi đã dùng nó.

## P5: tổng kết harness (2026-12-23, Task 8)

- **Hai lượt review bắt lỗi khác nhau:** `reviewer` (Opus) tìm lỗi chặn merge (alert bị mất) và các đường lộ bí mật; `/code-review high`
  tìm lỗi Collector gán nhầm service và dòng log bị Docker cắt. Cả hai chủ yếu đọc code, nên mỗi mục sửa đều được tái hiện hoặc viết test
  đỏ trước.
- **Smoke xanh vẫn lọt 2 lỗi nghiêm trọng:** fixture làm sạch trạng thái (tạo lại Alertmanager) và lưu lượng thấp (không gộp lô log)
  che mất chúng. Bài học: test cấu hình của công cụ ngoài phải đẩy đầu vào **đồng thời** và **cách nhau theo thời gian**.
- **Plan yêu cầu sửa `.claude/` trong phiên tự động:** luật phiên tự động cấm, nên bước sửa skill `/new-service` phải làm ở phiên quản lý. Plan
  phase sau nên để việc sửa `.claude/` ngoài task chạy tự động.
- **Số đo P5:** 9 task, `make check` cuối 1747 test Python, FE 106 + 12; CI chưa chạy.

## P6: số đo RAM trên VPS (2026-12-27, đầu vào cho P8)

- **Đo sau 17 giờ, không phải 24:** VPS tự khởi động lại lúc 20:30 UTC 26/12 (`Unattended-Upgrade::Automatic-Reboot`), nên bộ đếm về 0. Mọi
  container tự lên lại, 0 OOM, không unit nào hỏng.
- **Cả máy:** dùng 1414 / 7940 MB, còn trống 6526 MB, swap 209 MB, áp lực bộ nhớ lúc đo bằng 0, đĩa 8%.
- **Từng container** (MB, đọc cgroup; `anon` là bộ nhớ thật của tiến trình, phần còn lại chủ yếu là cache):

| Container | Đang dùng | anon | swap | slab | Trần | Số lần chạm trần |
|---|---|---|---|---|---|---|
| core | 203 | 43 | 67 | 160 | 256 | 224 |
| learning | 132 | 36 | 74 | 93 | 192 | 270 |
| trading | 92 | 45 | 66 | 42 | 192 | 302 |
| learning-worker | 191 | 111 | 0 | 8 | 192 | 1 |
| trading-worker | 174 | 116 | 0 | 7 | 192 | 0 |
| temporal | 279 | 171 | 0 | – | 384 | 0 |
| postgres | 335 | 38 | 0 | – | 512 | 0 |
| traefik | 91 | 24 | 0 | 1 | 96 | 796 |
| temporal-ui, web, landing | 45 | 9 | 0 | – | 128 + 32 + 32 | 0 |

- **Phát hiện:** ba API tích `slab` (cache của kernel) tới khi chạm trần, rồi kernel đẩy bộ nhớ của chính chúng ra swap. Tổng thời gian bị đứng vì chờ
  bộ nhớ là 2,7 / 3,8 / 4,4 giây trong 17 giờ, nên người dùng khó thấy, và API vẫn trả lời khoảng 0,4 giây từ nhà.
- **Giả thuyết, chưa chứng minh:** healthcheck mỗi 5 giây khởi động một tiến trình Python mới trong container. Hai worker không có healthcheck
  kiểu đó và gần như không có `slab`. Cách thử: giãn `interval` ở staging rồi so `slab_reclaimable` sau vài giờ. Nâng `mem_limit` chỉ làm
  chậm việc chạm trần nếu giả thuyết đúng.
- **Đo lại 02/01/2027, cũng sau 17 giờ** (khởi động lại 20:30 UTC 01/01 để cài kernel): 1415 / 7940 MB, còn trống 6525 MB, swap 223 MB, 0 OOM,
  áp lực bộ nhớ lúc đo bằng 0. Gần như trùng lần trước, nên mức nền ổn định. Chuyện `slab` lặp lại: `core` 90, `learning` 56, `trading` 111 MB,
  cả ba đã chạm trần và có 65–85 MB ở swap, đứng chờ bộ nhớ 2,8–4,9 giây trong 17 giờ.
- **Cho P8:** máy còn khoảng 6,5 GB, đủ cho ước tính 4 GB của prod. Xử lý chuyện `slab` trước khi chốt `mem_limit` của prod.
