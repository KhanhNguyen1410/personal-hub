# Personal Hub — Spec v1.14

> Trạng thái: **ĐÃ CHỐT v1.7 (16/12/2026)**, sửa v1.9 (22/12/2026: quay lại Bybit testnet), v1.11 (23/12/2026: trading chuyển sang paper trên giá công khai). Dùng làm đầu vào để lập plan P0. Các quyết định được hoãn có ghi rõ ở §15 kèm thời điểm phải quyết. Chưa có code.
> File này là nguồn sự thật cho mọi plan và session Claude Code. Nếu code mâu thuẫn với spec thì hỏi Khánh, không tự sửa spec.

---

## 0. Hiểu biết chung (đã xác nhận)

1. Một **website cá nhân duy nhất** trên domain của Khánh, gồm:
   - **Landing page công khai** giới thiệu bản thân.
   - **Hub quản trị**, phải đăng nhập, có menu riêng cho từng service.
2. Mỗi module là **một service riêng** (`trading`, `learning`, `studio`, ...). Thêm service mới **không phải sửa logic lõi**, chỉ cần: thêm 1 mục vào registry (§3.3) và tạo 1 thư mục module ở FE.
3. Mọi request đi qua **API Gateway**. Các service dùng **chung 1 PostgreSQL, mỗi service một schema riêng và một DB role riêng**.
4. Có một **auto engine** dùng chung: Temporal cho điều phối, Ansible cho hạ tầng.
5. **Mục tiêu chính** (theo thứ tự ưu tiên):
   1. Nắm được **flow xây dựng một hệ thống microservice từ đầu**, đến production.
   2. Dùng được **auto engine** (Temporal + Ansible) trong một hệ thống thật.
   3. **Nâng trình dùng Claude Code (harness engineering)**: CLAUDE.md, skills, subagents, hooks, permissions, plan → TDD → review (§11.6).

   Có công cụ dùng thật là lợi ích đi kèm. **Trading chỉ là một module minh hoạ.** Kiếm lợi nhuận hay chạy được tiền thật **không phải tiêu chí hoàn thành dự án.**
6. Đi từng bước: local → staging → production trên **Hostinger VPS**.
7. Backend Python (bản ổn định mới nhất), frontend React.
8. **Claude viết code, Khánh học bằng cách đọc code** đã được đánh dấu (§11).
9. **Mọi đoạn code đều có test** để Khánh tự sửa và kiểm tra lại (§10).
10. Thông báo và duyệt việc qua Hub và **Telegram**.

---

## 1. Mục tiêu, ngoài phạm vi, hoãn lại

### Mục tiêu
- G1. Website gồm landing công khai và Hub. Menu Hub tạo động theo registry.
- G2. Mỗi service deploy và lỗi **độc lập**. Một service chết (kể cả `core`) thì các service khác vẫn phục vụ được request có token hợp lệ.
- G3. Việc tự động đi qua Temporal: quan sát được, retry được, không mất trạng thái.
- G4. Hạ tầng là code (Ansible). Không sửa tay trên server.
- G5. Có CI/CD, nhiều môi trường, giám sát, backup off-site, quản lý bí mật.
- G6. Mọi module có test tự động. CI chặn merge khi test fail hoặc coverage thấp.
- G7. Có một bộ **harness Claude Code** của riêng dự án (CLAUDE.md, skills, subagents, hooks, lệnh tắt), được cải tiến dần qua từng phase và có ghi lại những gì hiệu quả (§11.6).

### Ngoài phạm vi
Đa người dùng · Kubernetes · Micro-frontend · Giao dịch tiền thật tự động hoàn toàn.

### Hoãn lại đến khi có nhu cầu thật (ghi nhận để học sau)
Terraform (tạo VPS 1 lần bằng tay, ghi runbook) · Molecule · mTLS nội bộ · danh sách đen `jti` · schemathesis · Event-Driven Ansible · tách VPS staging/prod (xem §8).

---

## 2. Nguyên tắc thiết kế

1. **Service sở hữu dữ liệu riêng:** schema riêng và DB role riêng, chỉ có quyền trên schema của mình.
2. **Giao tiếp qua hợp đồng:** REST qua gateway, có version `/v1`, lỗi theo chuẩn RFC 9457 (§12.1). Việc dài và bất đồng bộ đi qua Temporal. Schema chung đặt trong `contracts/`.
3. **Temporal là nơi duy nhất chứa logic tự động hoá dài hạn.**
4. **Con người duyệt các hành động rủi ro.** Chỉ `core` được gửi signal duyệt (§4.4).
5. **Mọi thứ là code, đi qua Git.**
6. **12-factor:** config qua biến môi trường, service không trạng thái, log JSON ra stdout.
7. **Không có test thì chưa xong.**
8. **Chỉ thêm độ phức tạp khi có lý do**, và ghi lý do vào ADR.

---

## 3. Kiến trúc

```
                      Internet (yourdomain.com)
                                │ HTTPS
                 ┌──────────────▼──────────────┐
                 │ API GATEWAY — Traefik v3     │ TLS, routing, strip prefix,
                 │                              │ rate limit, headers, CORS,
                 │                              │ X-Request-Id
                 └──┬──────────────┬────────────┘
         /  (static)│              │ /api/<svc>/v1/*
     ┌──────────────▼─┐   ┌────────▼───────────────────────────────────────┐
     │ landing (static)│  │ core │ learning │ trading │ ops │ telegram-bot  │
     │ /hub → SPA      │  │ API (FastAPI) [+ Worker nếu service có workflow]│
     └─────────────────┘  │ mỗi service tự verify JWT bằng JWKS (cache)     │
                          └────────┬───────────────────────────────────────┘
                                   │ start / query (API)   signal (chỉ core)
                          ┌────────▼────────┐
                          │ Temporal Server │
                          └────────┬────────┘
       PostgreSQL: schema core | learning | trading | ops (+ DB riêng cho Temporal)
```

### 3.1 API Gateway — Traefik v3
- **Gateway không gọi `core` để xác thực.** Mỗi service tự verify JWT offline (§3.4). Nhờ vậy `core` chết thì các service khác vẫn chạy (G2), và không phải kiểm tra trùng hai lần.
- Gateway làm: TLS Let's Encrypt, routing, **strip prefix** `/api/<svc>`, rate limit (chặt hơn ở `/api/core/v1/auth/*`), security headers, CORS chỉ cho domain của Hub, tạo `X-Request-Id`, access log.
- Dashboard nội bộ (Traefik, Temporal UI, Grafana) **không public**: chỉ truy cập qua SSH tunnel.
- So sánh với Kong / APISIX: ghi trong ADR-002.

### 3.2 Bảng route

| Đường dẫn public | Tới (nội bộ) | Cần token |
|---|---|---|
| `/` , `/about`, ... | `landing` (static) | Không |
| `/hub/*` | `web` (SPA) | Không (SPA tự gọi login) |
| `/api/core/v1/auth/login`, `/refresh`, `/logout` | `core:8000/v1/auth/...` | Không (refresh/logout dùng cookie) |
| `/api/core/v1/public/*` (nội dung landing) | `core:8000/v1/public/...` | Không |
| `/api/core/v1/*` (còn lại) | `core:8000/v1/...` | Có |
| `/api/<svc>/v1/*` | `<svc>:8000/v1/...` | Có |
| *(không public)* JWKS | `http://core:8000/.well-known/jwks.json` | Nội bộ |

- `iss` cố định: `https://<domain>/api/core`. Có biến cấu hình cho từng môi trường.

### 3.3 Service registry & manifest
- **Registry tĩnh** đặt ở `core`: file `deploy/registry.yaml` (tên, URL nội bộ, icon, thứ tự menu). Chọn cách tĩnh thay vì cho service tự đăng ký, vì đơn giản và dễ test hơn.
- `core` gọi `GET /manifest` của từng service với **timeout 2s, cache 30s**. Service không phản hồi thì đánh dấu `unavailable`.
- FE dựng menu từ `GET /api/core/v1/registry`. Mỗi service có một thư mục `web/src/modules/<svc>` để đăng ký route.

### 3.4 Authentication & Authorization (tự dựng trong `core`, theo chuẩn OIDC/OAuth2)

> Quyết định: **tự dựng** auth trong `core`, không dùng IdP có sẵn như Keycloak. **Claude viết code auth, Khánh học qua code đã đánh dấu.** Các service chỉ phụ thuộc vào **JWKS + claims chuẩn**, nên sau này có thể đổi sang Keycloak. Xem ADR-003.
>
> **Tài liệu học riêng cho auth** (vì đây là phần lõi): `docs/learn/p1-auth.md` gồm sơ đồ luồng login / refresh / verify / rotation; các đoạn code then chốt (ký và verify JWT, hash argon2, refresh rotation, `require_scope`) có `# LEARN:` / `# WATCH:` / `# JAVA≈:` (so với Spring Security); các lỗi bảo mật thường gặp và test nào đang chặn chúng.

**Vai trò**
- `core` = **Identity Provider**, nơi duy nhất phát hành token và công bố JWKS (nội bộ).
- **Mỗi service** = resource server: tự verify JWT bằng JWKS (cache, tự làm mới khi gặp `kid` lạ), rồi tự kiểm tra quyền.

**Token**
| Loại | Định dạng | Thời hạn | Lưu ở đâu |
|---|---|---|---|
| Access token | JWT **RS256**, có `kid` | 15 phút | Bộ nhớ của SPA (không dùng localStorage) |
| Refresh token | Chuỗi ngẫu nhiên, DB chỉ lưu **hash** | 7 ngày | Cookie `httpOnly; Secure; SameSite=Strict; Path=/api/core/v1/auth` |
| Service token | JWT (client credentials) | 15 phút | Bộ nhớ của service / worker |

- **Claims:** `iss`, `sub`, `aud: "hub-api"` (**một audience chung** cho mọi service), `exp`, `iat`, `jti`, `scope`. Mỗi service phân quyền qua scope, ví dụ `learning:write`, `trading:read`, `trading:execute`, `ops:run`, `approval:decide`.
- **Refresh rotation:** mỗi lần refresh thì huỷ token cũ. Token cũ bị dùng lại thì **huỷ cả chuỗi** và gửi cảnh báo qua `Notifier`.
- **Logout-all:** tăng `token_version`, mọi refresh sau đó bị từ chối. Access token đang còn hạn thì chấp nhận độ trễ tối đa 15 phút.
- **Xoay khoá ký:** JWKS chứa cả khoá cũ lẫn khoá mới trong giai đoạn chuyển tiếp. Có lệnh `make rotate-keys` và runbook.

**Endpoints (`core`, tiền tố `/v1`)**
`auth/login` · `auth/refresh` · `auth/logout` · `auth/logout-all` · `auth/token` (client credentials, từ P3) · `auth/2fa/*` (P6) · `/.well-known/jwks.json` · `/.well-known/openid-configuration`

**Authorization**
- Mức 1, scope: `Depends(require_scope("trading:execute"))`, tương đương `@PreAuthorize` bên Spring.
- Mức 2, quyền trên dữ liệu: service tự kiểm tra trong DB.
- Hành động rủi ro cao cần đủ scope **và** một bước duyệt (`ApprovalRequest`).

**Service ↔ service (từ P3)**
- Mỗi service / worker / bot có `client_id` và secret riêng, lấy service token với scope hẹp qua `auth/token`. Worker **không bao giờ** cầm token của người dùng.

**Bảo vệ đăng nhập**
- Mật khẩu hash bằng **argon2id**.
- Rate limit ở gateway, cộng **backoff theo IP** (chậm dần, chặn tạm thời theo IP). **Không khoá tài khoản**, vì chỉ có 1 người dùng, ai cũng có thể cố tình gõ sai để khoá bạn ra ngoài.
- **TOTP 2FA bắt buộc trước khi lên internet (P6).**
- CSRF: `SameSite=Strict` cộng kiểm tra header `Origin` ở các endpoint dùng cookie.
- **Notifier interface:** P1 dùng bản stub (log), P3 cắm Telegram vào. Dùng để báo đăng nhập từ IP lạ, refresh bị dùng lại, và các cảnh báo khác.

**Thư viện chung `libs/hub_common/auth`:** `JWKSClient` · `verify_token()` · `require_scope()` · `ServiceTokenProvider` (P3) · fixture test phát hành token giả.

**Quan sát auth:** metric đếm 401 / 403 / số lần backoff / refresh bị dùng lại; mọi lần login (thành công hay thất bại) đều ghi vào audit log.

**Test bắt buộc (gắn theo phase)**
- **P1:** token hết hạn / sai chữ ký / sai `aud` / sai `iss` bị từ chối · thiếu scope thì trả 403 · refresh rotation · dùng lại refresh cũ thì huỷ cả chuỗi · logout-all · JWKS xoay key (khoá cũ và mới đều verify được) · backoff theo IP · CSRF bị chặn khi `Origin` lạ.
- **P3:** client credentials đúng scope · Telegram từ `chat_id` lạ bị từ chối · duyệt đồng thời (Hub và Telegram) chỉ một lần thành công.
- **P6:** 2FA bắt buộc khi đăng nhập.

---

## 4. Các service

| Service | Phase | Chức năng | Có worker? |
|---|---|---|---|
| **core** | P1 | Auth, registry, nội dung landing, thông báo, audit, `ApprovalRequest` + API duyệt | Có (từ P3) |
| **learning** | P2 | Task kanban, note markdown, tài liệu; sau đó RAG | Có (từ P3) |
| **telegram-bot** | P3 | Gửi thông báo, nút Duyệt/Từ chối → gọi API duyệt của core | Không |
| **trading** | P4 | Dữ liệu Bybit futures, chiến lược, backtest, risk gate, paper, nhật ký | Có |
| **ops** | P7 | Sức khoẻ hệ thống, lịch sử deploy, playbook | Có |
| **studio** | Sau P8 | Sản xuất nội dung / video | Có |
| `agent` | — | **Là thư viện** `libs/hub_common/llm` (interface `LLMProvider`), không phải service (§4.3) | — |

> ✅ Đã xác nhận: **learning** = học tập và công việc; **studio** = sản xuất nội dung / video. Chi tiết studio sẽ lên plan sau (spec riêng).

### 4.1 Trading

> Phạm vi: **code thật, chạy thật trên giá công khai của Bybit**, tài khoản giả lập (ADR-019). Luồng đầy đủ gồm: dữ liệu thị trường thật (công khai) → chiến lược → risk gate → duyệt (Hub/Telegram) → **mở vị thế giả lập** → quét SL/TP → nhật ký.
> - **FakeExchange chỉ dùng trong test và CI**, để test nhanh và tái lập được. Code chạy thật dùng `PaperExchange`.
> - Cái **không** bắt buộc là *thời gian chạy dài* (paper 100 lệnh) và *lợi nhuận*. Hai thứ này chạy nền và không chặn phase nào. Tiêu chí Live bên dưới chỉ áp dụng nếu sau này Khánh muốn dùng tiền thật.
**Định nghĩa môi trường**
- **Backtest:** chạy chiến lược trên dữ liệu lịch sử, có tính phí và trượt giá.
- **Paper:** dữ liệu thị trường mainnet thật, lệnh **mô phỏng nội bộ** (không gửi lên sàn), SL/TP xét bằng nến 1 phút đã đóng, để đánh giá hiệu quả chiến lược.
- **Live:** tiền thật, chỉ bật sau khi đạt tiêu chí.

**Chiến lược khởi đầu:** RSI (mean-reversion có lọc xu hướng) và price action (phá vỡ / test lại vùng hỗ trợ–kháng cự). Cả hai cài theo interface `Strategy`.

**Tiêu chí chuyển sang Live** (✅ đã chốt, phải đạt tất cả):
- Winrate ≥ **75%** (mục tiêu của Khánh)
- Số lệnh paper ≥ **100**. Nếu 1 tháng chưa đủ 100 lệnh thì kéo dài thời gian paper. Với 30 lệnh, winrate 75% vẫn có thể chỉ là may mắn.
- Profit factor > 1.3, expectancy > 0 (đã tính phí và trượt giá), max drawdown < 10%
- Kết quả paper không lệch quá xa so với backtest cùng giai đoạn

> ⚠️ Không chỉ nhìn winrate: thắng +1%, thua −4% thì dù winrate 75% vẫn lỗ.

**An toàn (bắt buộc, mỗi mục có test)**
- **Risk gate là một bước riêng** nằm *trước* activity đặt lệnh, không nằm trong code chiến lược. Gồm: tối đa % vốn mỗi lệnh, thua lỗ tối đa mỗi ngày, số lệnh tối đa mỗi ngày, đòn bẩy tối đa.
- **Activity đặt lệnh:** `RetryPolicy(maximum_attempts=1)` (Temporal mặc định retry vô hạn); dùng `orderLinkId` duy nhất. Nếu timeout thì **tra lại lệnh theo `orderLinkId`** để đối soát, không gửi lại.
- **Stop-loss là một phần của vị thế giả lập**; worker tắt rồi bật lại vẫn xét đủ các nến đã qua. *Áp dụng khi có Live:* mỗi lệnh có stop-loss đặt sẵn trên sàn, không phụ thuộc vào việc bot còn sống.
- **Kill switch** (trên Hub và Telegram): huỷ mọi lệnh chờ → đóng mọi vị thế → chặn lệnh mới cho đến khi bật lại thủ công.
- *Áp dụng khi có Live:* API key: tắt quyền rút tiền, giới hạn theo IP VPS, chỉ trading-service đọc được.
- Mặc định mọi lệnh đều phải duyệt.

### 4.2 Telegram
- Bot chỉ phản hồi `chat_id` của Khánh. Token bot lưu trong secret.
- Gửi: yêu cầu duyệt (kèm nút inline), cảnh báo, tóm tắt ngày.

### 4.3 LLM (`libs/hub_common/llm`)
- Interface `LLMProvider`. Hiện tại chỉ có **bản rule-based** chạy trên server.
- `claude -p` (Claude Code với gói subscription) **chỉ dùng trên máy cá nhân, chạy thủ công**, không chạy trên VPS và không tự động. Lý do: điều khoản sử dụng gói subscription, và phải lưu phiên đăng nhập trên server.
- Khi có API key thì thêm `ClaudeAPIProvider`, không phải sửa nơi gọi.

### 4.4 Luồng duyệt (một nguồn sự thật)
```
Workflow tạo ApprovalRequest (qua activity → core) → core gửi Notifier (Hub + Telegram)
Khánh bấm (Hub hoặc Telegram) → POST /api/core/v1/approvals/{id}/decision
core: UPDATE approvals SET status=... WHERE id=? AND status='pending' AND expires_at>now()
      ├─ 0 dòng → 409 (đã xử lý hoặc đã hết hạn)
      └─ 1 dòng → ghi audit (ai, kênh, lúc nào) → gửi signal tới workflow
Hết hạn → workflow timeout → mặc định **từ chối**
```
- **Chỉ `core` gửi signal duyệt.** telegram-bot chỉ gọi API trên bằng service token có scope `approval:decide`.

---

## 5. Auto engine

### 5.1 Temporal
- Dùng cho: Schedules, quy trình nhiều bước có retry và timeout, human-in-the-loop, việc chạy dài.
- Quy ước: workflow phải deterministic, mọi I/O nằm trong activity; workflow ID có ý nghĩa; **mỗi activity khai báo `RetryPolicy` rõ ràng** (không dựa vào mặc định); đổi logic thì dùng `workflow.patched()`; có test replay trong CI.
- Chỉ service nào có workflow mới chạy worker.

### 5.2 Ansible
- Cấu hình VPS (user, SSH hardening, firewall, Docker), deploy theo image tag, playbook vận hành. Whitelist của P7 chỉ có `restart_service`; backup là systemd timer (P6), log do Docker tự xoay. Dùng `ansible-lint`.
- **Tự phục hồi ở P7, giới hạn quyền:** `ansible-runner` chạy **trên host** dưới một **user riêng không có root**, `ops` gửi yêu cầu qua Unix socket (ADR-022); chỉ được chạy các playbook nằm trong **whitelist**. Không mount Docker socket vào container ops. Restart service đi qua một script có `sudo` giới hạn đúng lệnh cho phép.

---

## 6. Công nghệ (chốt version ở P0)

> Quy tắc: dùng **bản ổn định mới nhất tại thời điểm P0** mà toàn bộ thư viện quan trọng đều hỗ trợ. Ghi version đã chốt vào ADR-005 và lockfile.

| Lớp | Lựa chọn |
|---|---|
| BE | Python mới nhất mà `temporalio`, `asyncpg`, `argon2-cffi` có wheel (dự kiến 3.15, dự phòng 3.14) |
| Package | `uv` workspace |
| API | FastAPI, Pydantic v2 |
| Auth | `joserfc` hoặc `PyJWT[crypto]`, `argon2-cffi`, `pyotp` (chốt ở P1) |
| DB | PostgreSQL, SQLAlchemy 2 (async), Alembic |
| Engine | Temporal Server (self-host), SDK `temporalio` |
| Gateway | Traefik v3 |
| FE | React (mới nhất, dự kiến 19.x), TypeScript, Vite, TanStack Query, TanStack Router |
| Landing | Build tĩnh riêng bằng Astro, component React + **3D: `three` dùng trực tiếp** (sửa 26/12/2026 theo design) |
| Telegram | `aiogram` hoặc `python-telegram-bot` (chốt ở P3) |
| Trading | API công khai Bybit v5 (`GET /v5/market/*`, không key) qua `httpx` tự viết, không thêm dependency (ADR-013); tài khoản giả lập trong Postgres (ADR-019); chỉ báo và backtest tự viết bằng `Decimal` (ADR-014); `lightweight-charts` cho biểu đồ. Chốt ở P4b (23/12/2026). |
| Test | pytest, pytest-asyncio, testcontainers, hypothesis, Temporal `WorkflowEnvironment`, Vitest, Testing Library, Playwright |
| Chất lượng | ruff, mypy/pyright, pre-commit, coverage gate |
| Đóng gói | Docker, Compose (có profiles), GHCR |
| CI/CD | GitHub Actions + GitHub Environments |
| Bí mật | **SOPS + age** |
| Quan sát | OpenTelemetry (trace), Prometheus, Grafana, Loki, Tempo, Alertmanager → Telegram bằng bot riêng (ADR-017, 018). Chốt ở P5. |

---

## 7. Cấu trúc repo

```
personal-hub/
  CLAUDE.md
  docs/ spec.md  plan-pX.md  adr/  learn/  runbooks/
  contracts/
  libs/hub_common/  auth/  llm/  db/  temporal/  otel/  testing/
  services/
    core/ learning/ trading/ ops/ telegram_bot/ (studio/)
      ├─ src/<svc>/ domain/ application/ adapters/{http,db,temporal,...} bootstrap.py  (§10.6)
      ├─ migrations/
      └─ tests/ unit/ integration/ workflow/
  web/        src/hub/shell/  src/modules/<svc>/   tests/  e2e/
  landing/    (build tĩnh)
  deploy/     compose/ (profiles)  traefik/  monitoring/  registry.yaml
              ansible/  inventories/  roles/
              secrets/  (*.enc.yaml, mã hoá bằng SOPS)
  .github/workflows/
```

---

## 8. Môi trường & ngân sách tài nguyên

| Env | Ở đâu | Trading | Deploy |
|---|---|---|---|
| dev | Máy Khánh, Compose **profiles** (chỉ bật service đang làm), hot reload, seed data | Paper | `make up profile=...` |
| staging | Hostinger VPS, subdomain `staging.` | Paper | Tự động khi merge `main` |
| prod | Hostinger VPS, domain chính | Paper → Live | Tag release + duyệt tay |

**Ngân sách RAM ước tính cho 1 môi trường** (đặt `mem_limit` cho mọi container):
| Thành phần | RAM |
|---|---|
| Postgres (app + Temporal) | 512 MB |
| Temporal server + UI | 512 MB |
| Traefik | 96 MB |
| core, learning, trading, ops: API ×4 + worker ×4 | 8 × ~120 MB ≈ 1 GB |
| telegram-bot, web/landing (static) | ~150 MB |
| Prometheus + Grafana + Loki + Tempo + Alertmanager + OTel collector | 1,5 GB (trần; đo ~0,75–0,9 GB) |
| **Tổng** | **≈ 4 GB** |

- **Chạy chung 1 VPS 8 GB:** staging không chạy stack giám sát và `telegram-bot`, khoảng 2.3 GB; prod (P8) khoảng 4 GB.
- **Gói VPS: Hostinger KVM 2 (8 GB)**, Ubuntu LTS, staging ở `staging.ndk-studio.tech` (ADR-020). Từ P0 đến P5 mọi thứ chạy local; Ansible thử trên máy ảo local trước. VPS tự kéo bản phát hành, GitHub không có quyền vào VPS (ADR-021). DNS quản lý tại **Hostinger**.

---

## 9. Lộ trình

Mỗi phase xong khi: **CI xanh**, đạt tiêu chí bên dưới, có `docs/learn/pX.md` và file lưu ý cho từng task ở `docs/notes/pX/`.

| Phase | Nội dung | Tiêu chí xong (đo được) |
|---|---|---|
| **P0 Nền móng** | Monorepo, uv, ruff/mypy/pytest, pre-commit, Compose profiles (Postgres), Makefile, CI, coverage gate, `CLAUDE.md`, harness ban đầu (§11.6–11.7: permissions, 3 subagent, cài plugin), ADR-001/004/005, khung `docs/learn/p0.md` | `make check` xanh; CI chạy trên PR và chặn khi coverage thấp; `make up` chạy Postgres với role riêng cho từng schema |
| **P1 Gateway + Core + Web** | Traefik, core (auth P1 theo §3.4, registry, health), `hub_common.auth`, landing 3D (§12.4), Hub shell, menu động | Mọi test auth P1 xanh; e2e: login → thấy menu → logout; tắt 1 service giả thì menu báo `unavailable` trong ≤ 30s; CORS lạ bị chặn; login vượt rate limit trả 429; TLS chạy local (cert tự ký) |
| **P2 Learning** | Task kanban, note, tài liệu | CRUD có test integration với Postgres thật; migration lên/xuống chạy được |
| **P3 Engine + Telegram** | Temporal, `ApprovalRequest`, luồng duyệt §4.4, telegram-bot, client credentials, workflow "kế hoạch buổi sáng" | Kill worker giữa workflow → chạy tiếp; duyệt từ Hub hoặc Telegram, bấm đồng thời chỉ 1 lần thành công; hết hạn thì từ chối; có test replay |
| **P4 Trading** | Interface `Exchange` (FakeExchange cho test + Bybit adapter), dữ liệu, 2 chiến lược, backtest, risk gate, workflow duyệt → lệnh, nhật ký, kill switch | Toàn bộ luồng chạy end-to-end với **FakeExchange** trong test; golden test backtest; test: vượt giới hạn bị chặn, timeout đặt lệnh thì đối soát chứ không gửi lại, kill switch đóng hết vị thế; Bybit adapter có test với dữ liệu ghi sẵn (không gọi sàn thật trong CI). **Chạy thật bằng paper trên giá công khai (P4b):** lấy dữ liệu realtime, ít nhất 1 vòng đầy đủ tín hiệu → duyệt qua Telegram → mở vị thế giả lập có stop-loss → đóng → nhật ký hiện trên Hub; kill switch thử trên tài khoản giả lập; có lệnh `make paper-smoke` để chạy lại. *Tuỳ chọn, chạy nền:* paper dài ngày. |
| **P5 Quan sát** | OTel, dashboard, log, cảnh báo → Telegram | Kịch bản: cố ý làm trading-worker lỗi → nhận cảnh báo Telegram → từ cảnh báo mở được log và trace cùng `X-Request-Id` |
| **P6 CI/CD + staging** | Đề xuất và chốt gói VPS; image theo SHA, Ansible roles, SOPS, deploy staging, **2FA**, **backup `pg_dump` hằng ngày** (đích lưu cấu hình được, §12.2), migration chạy thành job riêng trước khi deploy | Merge → staging tự cập nhật; rollback 1 lệnh; restore thử từ backup thành công; không login được nếu thiếu 2FA |
| **P7 Ops** | Health-check workflow, `ansible-runner` (quyền giới hạn theo §5.2), lịch sử deploy | Stop 1 worker → phát hiện ≤ 5 phút → duyệt → restart → ghi log; playbook ngoài whitelist bị từ chối (có test) |
| **P8 Production** | Prod, hardening, release có duyệt, runbook sự cố; (tuỳ chọn) bật paper trading chạy nền | Đạt `docs/runbooks/security-checklist.md` (viết trong P6); diễn tập restore hằng tháng. **Cổng chặn:** không bật Live trading khi chưa có backup off-site. |
| **Sau P8** | Studio, RAG nâng cao, Claude API | — |

---

## 10. Chiến lược test (bắt buộc)

| Tầng | Kiểm tra gì | Công cụ |
|---|---|---|
| Unit | Logic thuần: RSI, tín hiệu, risk gate, quyền | pytest, hypothesis |
| Integration | Repository / API với Postgres thật | pytest + testcontainers, httpx |
| Workflow | Workflow Temporal (tua nhanh thời gian), replay | `WorkflowEnvironment` |
| FE | Component, hook | Vitest + Testing Library |
| E2E | Login, duyệt, kill switch | Playwright |
| Hạ tầng | Lint playbook, chạy thử trên VM local | ansible-lint, `--check` |
| Trading | Backtest cho kết quả cố định trên dữ liệu mẫu (golden test) | pytest + fixture |

**Quy tắc**
- TDD. Coverage tối thiểu **85% cho `domain/`**, 70% toàn service. CI chặn khi thấp hơn.
- Chạy bằng một lệnh: `make test`, `make test s=trading`.
- Tên test mô tả hành vi, ví dụ `test_order_rejected_when_daily_loss_limit_exceeded`.
- **Mỗi quy tắc trong spec có ít nhất 1 test** → đọc `tests/` là hiểu hệ thống.

**Lưu ý theo task (`docs/notes/pX/task-NN-<tên>.md`)**: P0 đến P6 Claude viết toàn bộ code. P7 và P8 cùng luyện code: Khánh viết `domain/`, Claude viết test trước, review và viết phần còn lại. Đóng mỗi task thì ghi một file gồm cách dùng, những chỗ dễ sai và giới hạn còn lại.

### 10.5 Định nghĩa "xong" cho mọi task (không code qua loa)
Một task chỉ được coi là xong khi **tất cả** đều đúng:
- **Chạy thật được**, không chỉ test pass: có lệnh để chạy hoặc demo (`make ...`), và Claude đã tự chạy rồi ghi kết quả vào `progress.md`.
- **Không còn code giả trong đường chạy thật:** không có `TODO`, `pass`, `NotImplementedError`, dữ liệu hard-code hay mock trong code production. Mock / fake chỉ được nằm trong `tests/`.
- **Xử lý lỗi đầy đủ:** timeout, retry có chủ đích, trả lỗi theo RFC 9457, log có `request_id`. Không nuốt exception.
- **Type đầy đủ** (mypy/pyright sạch), ruff sạch, có migration nếu đổi DB.
- **Cấu hình qua env**, không hard-code URL hay secret. Có `.env.example` cập nhật.
- Có test (unit + integration với hạ tầng thật: Postgres, Temporal test server) và coverage đạt ngưỡng.
- Tích hợp với dịch vụ bên ngoài (giá công khai Bybit, Telegram) phải có **smoke test chạy thật** (thủ công hoặc theo lịch), ngoài phần test dùng dữ liệu ghi sẵn trong CI.
- Claude dùng `superpowers:verification-before-completion`: **có bằng chứng chạy được rồi mới báo xong.**

### 10.6 Chất lượng code: SOLID & Clean Code

**Kiến trúc trong mỗi service: Ports & Adapters (Hexagonal), chia 4 lớp**
```
src/<svc>/
  domain/          # Entity, value object, quy tắc nghiệp vụ thuần. KHÔNG import FastAPI/SQLAlchemy/Temporal/httpx
  application/     # Use case (1 class / 1 hành động), định nghĩa PORT (Protocol): Repository, Exchange, Notifier, Storage, LLMProvider
  adapters/        # Hiện thực port: db/ (SQLAlchemy), bybit/, telegram/, temporal/ (workflows, activities), http/ (FastAPI router)
  bootstrap.py     # Composition root: nối port ↔ adapter (dependency injection), nơi DUY NHẤT tạo object cụ thể
```
- Chiều phụ thuộc chỉ đi vào trong: `adapters → application → domain`. **Kiểm tra tự động bằng `import-linter` trong CI.**
- Router FastAPI và activity Temporal chỉ làm mỏng: nhận input → gọi use case → trả output. Không chứa logic nghiệp vụ.
- `# JAVA≈:` tương đương Clean Architecture với Spring: `@Service` = use case, interface `Repository` = port, `@Repository impl` = adapter, `@Configuration` = composition root.

**SOLID, áp dụng theo kiểu Python**
| Nguyên tắc | Áp dụng trong dự án |
|---|---|
| **S** – Single Responsibility | Một use case làm một việc: dùng **hàm thuần** khi không cần giữ dependency; dùng class nhỏ (dependency truyền vào constructor, một phương thức `__call__`/`execute`) khi cần. Tách riêng: `Strategy` (ra tín hiệu) · `RiskGate` (chặn) · `OrderExecutor` (đặt lệnh) · `TradeJournal` (ghi). |
| **O** – Open/Closed | Thêm chiến lược bằng cách thêm class implement `Strategy` và đăng ký vào registry, không sửa code có sẵn. Thêm service mới bằng registry (§3.3). |
| **L** – Liskov | Mọi adapter của cùng một port phải dùng thay nhau được: `FakeExchange` và `PaperExchange` chạy **chung một bộ contract test**. |
| **I** – Interface Segregation | Port nhỏ, đúng nhu cầu: `MarketDataReader`, `OrderPlacer`, `PositionReader` thay vì một interface `Exchange` khổng lồ. |
| **D** – Dependency Inversion | Use case phụ thuộc vào `Protocol` (typing), nhận dependency qua constructor. FastAPI `Depends` và worker chỉ lấy object từ `bootstrap.py`. |

**Quy tắc Clean Code (bắt buộc, có công cụ kiểm tra khi có thể)**
- **Đặt tên** theo nghiệp vụ, rõ ý: `calculate_position_size()`, không viết `calc()` hay `do_it()`. Không viết tắt khó hiểu.
- **Hàm ngắn**, làm một việc: mục tiêu ≤ ~30 dòng, độ phức tạp ≤ 10 (`ruff` C901). Tối đa 4 tham số; nhiều hơn thì gom thành object.
- **Không có magic number:** dùng hằng số có tên, hoặc lấy từ config (Pydantic Settings).
- **Ưu tiên bất biến:** value object dùng `@dataclass(frozen=True, slots=True)` hoặc Pydantic `frozen`. Tiền và giá dùng `Decimal`, **không dùng float**.
- **Type đầy đủ**, mypy/pyright ở chế độ strict cho `domain/` và `application/`.
- **Lỗi có kiểu riêng:** mỗi service có cây exception riêng (ví dụ `DomainError` → `RiskLimitExceeded`). Adapter HTTP map exception sang RFC 9457. Không `except Exception: pass`.
- **Không lặp code (DRY)**, nhưng chỉ trừu tượng hoá khi đã lặp ≥ 3 lần (*rule of three*).
- **YAGNI / KISS:** không tạo interface khi mới chỉ có một hiện thực *và* không cần thay thế trong test. Áp dụng SOLID **vừa đủ**, không viết kiểu "Java trong Python" (factory của factory, getter/setter thừa).
- **Comment giải thích *vì sao*,** không lặp lại *cái gì*. Docstring cho public API của mỗi module.
- **Test cũng phải clean:** cấu trúc Arrange–Act–Assert, mỗi test một hành vi, dùng fixture hoặc builder thay vì copy dữ liệu.
- **Pythonic:** context manager, comprehension vừa phải, `pathlib`, `enum`, `match` khi giúp code rõ hơn.

**Công cụ kiểm tra**
- CI: `ruff` (bật các nhóm E, F, I, B, UP, SIM, C90, PL, N, RUF), `mypy --strict` (domain/application), `import-linter` (chiều phụ thuộc), coverage.
- Skill `.claude/skills/code-conventions/`: tóm tắt mục này cùng ví dụ mẫu chuẩn (use case, port, adapter, test), để Claude viết theo đúng một kiểu thống nhất.
- Checklist của `reviewer` (§11.7) có mục SOLID & Clean Code. Vi phạm thì sửa trước khi merge.
- Ghi chú học tập: chỗ áp dụng một nguyên tắc thì đánh dấu, ví dụ `# LEARN: [DIP] use case chỉ biết Protocol OrderPlacer, nên test được bằng FakeExchange`.

### 10.7 Phong cách Python "senior" (Pythonic, không phải Java viết bằng Python)

Chuẩn tham chiếu: PEP 8, PEP 20 (*The Zen of Python*), cách viết trong *Fluent Python* / *Effective Python*, và cách các codebase như FastAPI, Pydantic, httpx tổ chức code.

**Nên làm**
- **Typing hiện đại:** `X | None`, `list[str]`, generic theo PEP 695 (`def first[T](xs: Sequence[T]) -> T`), `type Alias = ...`, `Self`, `@override`, `Final`, `Literal`. Port viết bằng **`typing.Protocol`** (structural typing), chỉ dùng ABC khi thật sự cần dùng chung implementation.
- **Mô hình dữ liệu:** `@dataclass(frozen=True, slots=True, kw_only=True)` cho value object trong domain; Pydantic chỉ dùng ở **ranh giới** (HTTP schema, config, contracts), không để lọt vào domain.
- **Hàm trước, class sau:** module là namespace. Logic không có trạng thái thì viết thành hàm, không bọc trong class chỉ có `@staticmethod`.
- **Async đúng cách:** không gọi code blocking trong `async` (nếu phải thì dùng `asyncio.to_thread`); dùng `asyncio.TaskGroup` cho việc chạy song song; `asyncio.timeout()` cho mọi I/O ra ngoài; dùng chung một `httpx.AsyncClient` theo vòng đời app (lifespan), không tạo mới cho mỗi request.
- **Quản lý tài nguyên:** `async with` / context manager cho DB session, client, lock; `contextlib` (`asynccontextmanager`, `ExitStack`).
- **EAFP** ("thử rồi bắt lỗi") khi hợp lý; bắt **exception cụ thể**; `raise ... from err` để giữ nguyên chuỗi lỗi.
- **Thư viện chuẩn trước:** `enum.StrEnum`, `pathlib`, `itertools`, `functools` (`cache`, `partial`, `singledispatch`), `collections`, `decimal`, `datetime` luôn có timezone (UTC).
- **Iterator/generator** khi xử lý luồng dữ liệu lớn (nến, log), thay vì nạp toàn bộ vào list.
- **`match`** cho rẽ nhánh theo cấu trúc dữ liệu hoặc trạng thái, khi nó giúp code rõ hơn `if/elif`.
- **Logging có cấu trúc** (`structlog`): `log.info("order_placed", symbol=..., order_link_id=...)`, không ghép chuỗi bằng f-string.
- **Config:** `pydantic-settings`, một object `Settings` được inject vào, không gọi `os.getenv` rải rác.
- **Đóng gói:** layout `src/`, `__all__` cho public API, `py.typed`, import tuyệt đối, không `import *`.
- **Docstring** kiểu Google cho public API; tên hàm và type phải đủ rõ để hàm private không cần docstring.

**Tránh (dấu hiệu "Java trong Python")**
- Getter/setter thừa → dùng thuộc tính, hoặc `@property` khi cần logic.
- Class `XxxManager`, `XxxHelper`, `XxxUtils` gom đủ thứ → tách thành hàm trong module đúng chỗ.
- Factory / builder / singleton tự chế → hàm, giá trị mặc định, hoặc composition root.
- Interface cho mọi thứ → chỉ tạo `Protocol` ở ranh giới (I/O) hoặc khi cần thay thế trong test.
- Kế thừa nhiều tầng → ưu tiên composition.
- Mutable default argument, biến toàn cục có trạng thái, `datetime.now()` không có tz, `float` cho tiền.
- `try/except` bọc cả khối lớn; `print` thay cho log; comment chỉ diễn giải lại code.

**Đảm bảo phong cách**
- Ruff bật thêm các nhóm `PIE`, `PT` (pytest style), `RET`, `ARG`, `DTZ` (datetime phải có tz), `ASYNC`, `PERF`, `FURB`, `TRY`, `FBT` (tránh tham số bool kiểu cờ).
- Skill `code-conventions` có **cặp ví dụ "nên / không nên"** cho từng mục trên.
- `reviewer` dùng checklist "Pythonic" riêng. Ghi chú học tập dùng `# JAVA≈:` để chỉ ra chỗ Python làm khác Java và vì sao.

---

## 11. Học qua code

1. Comment đánh dấu trong code: `# LEARN:` (vì sao làm vậy) · `# WATCH:` (chỗ dễ sai) · `# JAVA≈:` (so với Spring). Tìm nhanh: `grep -rn "LEARN:\|WATCH:" services/ libs/`
2. `docs/learn/pX.md`: sơ đồ luồng, 5–10 đoạn code quan trọng nhất (`file:dòng`), khái niệm Python mới, lỗi thường gặp, thứ tự nên đọc.
3. Khi code, Claude nói rõ đang làm gì và vì sao ở mỗi bước lớn.
4. Commit nhỏ, có ý nghĩa.
5. **Lưu mọi bước ra file** để Khánh tự đọc lại và hỏi khi cần (nhịp độ khoảng 2 giờ/ngày, không cố định):
   - `docs/progress.md`: nhật ký theo từng bước, mỗi bước một mục gồm ngày · đã làm gì · file đã đổi · lệnh để chạy hoặc kiểm tra · câu hỏi mở · bước tiếp theo.
   - `docs/plan-pX.md`: tick task nào đã xong.
   - `docs/learn/pX.md`: viết **trong lúc làm**, không để dồn đến cuối phase.
   - Mỗi session Claude Code bắt đầu bằng việc đọc `docs/progress.md` và kết thúc bằng việc cập nhật file đó, để có thể dừng và tiếp tục bất cứ lúc nào.

### 11.6 Harness Claude Code (mục tiêu học thứ 3)

Mục tiêu là học cách "cầm lái" Claude Code để nó **code đúng và tiết kiệm**. Harness là một phần của repo, được version cùng code, và cải tiến qua từng phase.

| Thành phần | Nằm ở đâu | Giới thiệu ở phase |
|---|---|---|
| `CLAUDE.md` gốc + `CLAUDE.md` theo từng service | root, `services/<svc>/` | P0, P2 |
| Permissions (cho phép / chặn lệnh: `git push`, migration prod, `rm -rf`, đọc `secrets/`) | `.claude/settings.json` | P0 |
| Lệnh tắt cho các việc lặp lại: `/new-service`, `/new-endpoint`, `/phase-close` (cập nhật progress, learn, notes) | `.claude/commands/` hoặc skills | P1–P2 |
| Skills riêng của dự án: quy ước FastAPI, viết test Temporal, quy ước comment `LEARN/WATCH/JAVA≈` | `.claude/skills/` | P1–P3 |
| Subagents: `explorer`, `verifier`, `reviewer` (§11.7); thêm agent khác khi có việc lặp lại | `.claude/agents/` | **P0** |
| Hooks: chạy `ruff`/test sau khi sửa file; chặn sửa `secrets/`; nhắc cập nhật `progress.md` khi kết thúc session | `.claude/settings.json` | P1–P3 |
| Plugins: superpowers (plan/TDD/review), code-review, frontend-design | đồng bộ từ tài khoản claude.ai, không khai trong repo; máy không đăng nhập tài khoản đó thì tự cài | P0 |
| Claude Code headless trong CI (tuỳ chọn, nếu có API key) | `.github/workflows/` | Sau P6 |

**Ghi lại để học**
- `docs/learn/harness.md`: mỗi phase thêm một mục gồm thành phần harness mới · vì sao thêm · trước/sau (Claude đỡ sai điều gì, đỡ tốn bao nhiêu lượt sửa) · những gì *không* hiệu quả.
- Trong `docs/progress.md`, mỗi bước ghi thêm: số lần Claude phải làm lại, nguyên nhân (thiếu context / sai quy ước / prompt mơ hồ), và cách đã sửa trong harness.
- Quy tắc: **Claude mắc cùng một lỗi lần thứ 2 thì phải sửa harness** (CLAUDE.md, skill hoặc hook), không chỉ sửa code.

### 11.7 Tối ưu sử dụng Claude (gói subscription có giới hạn)

**Nguyên tắc:** model mạnh để suy nghĩ, model rẻ để làm theo. Thói quen giữ context gọn quan trọng hơn cả việc chọn model.

**a) Phân công model**
| Việc | Model |
|---|---|
| Spec, plan phase, ADR, thiết kế auth / risk gate / workflow / luồng duyệt | **Opus** |
| Debug khó (race condition, replay Temporal, lỗi hạ tầng sau 2 lần thử thất bại) | **Opus** |
| Code theo plan đã duyệt (TDD), test, CRUD, UI, playbook | **Sonnet** (mặc định) |
| `/code-review` thường | **Sonnet** |
| Tìm / đọc code, chạy lint/test/smoke, tóm tắt log | **Haiku** (qua subagent) |
| Review bảo mật / kiến trúc ở các điểm dừng (cuối P1, P3, P4, trước P6) | **Opus** (qua `reviewer`) |

**b) Subagents (tạo ở P0)**
| Agent | Model | Tools | Dùng khi |
|---|---|---|---|
| `explorer` | haiku | Read, Grep, Glob (chỉ đọc) | Trước khi sửa module lạ hoặc cần tìm trong nhiều file. Trả về file:dòng + tóm tắt ≤ 15 dòng |
| `verifier` | haiku | Read, Bash (chỉ `make lint/test/smoke`) | Sau mỗi task. Chỉ trả về lỗi đã rút gọn, không đổ toàn bộ output |
| `reviewer` | opus | Read, Grep, Glob (chỉ đọc) | Ở các điểm dừng quan trọng. Theo checklist trong `.claude/agents/reviewer.md` |

- **Việc code chính làm ở phiên chính**, không giao cho subagent (subagent bắt đầu với context trống, phải đọc lại mọi thứ nên tốn hơn).
- Chỉ thêm agent mới khi một việc cụ thể lặp lại ≥ 3 lần, và ghi lý do vào `harness.md`.

**c) Thói quen bắt buộc (ghi vào `CLAUDE.md`)**
1. Mỗi task một phiên. `/clear` sau khi task xong và `progress.md` đã cập nhật.
2. `CLAUDE.md` gốc ≤ ~80 dòng. Chi tiết của từng service để trong `services/<svc>/CLAUDE.md` (chỉ nạp khi làm việc ở thư mục đó).
3. Prompt chỉ rõ file bằng `@path`, kèm tiêu chí xong.
4. Hook và lệnh test **chỉ in phần lỗi** (ví dụ `pytest -q --tb=short`, lọc output).
5. Plan bằng Opus phải đủ rõ để Sonnet làm theo mà không phải đoán. Task phải làm lại vì plan mơ hồ thì ghi lại nguyên nhân.
6. Sắp hết hạn mức: dừng lại, cập nhật `progress.md` (đang làm dở gì, bước tiếp theo), rồi tiếp tục ở phiên sau.
7. Debug thất bại 2 lần với Sonnet thì chuyển sang Opus, không thử mò lần thứ 3.

**d) Đo đếm để cải tiến**
- Mỗi mục trong `progress.md` ghi thêm: model đã dùng · số phiên · số lần làm lại và nguyên nhân · có chạm hạn mức không.
- Cuối mỗi phase, `docs/learn/harness.md` tổng kết: việc nào tốn nhất, đã chỉnh harness gì, lần sau làm khác đi thế nào.

**e) Triển khai theo phase**
| Phase | Làm gì |
|---|---|
| P0 | Tạo 3 agent, `CLAUDE.md` có mục "Model & token", lệnh `make` rút gọn output, mẫu ghi chép trong `progress.md` |
| P1 | Hook chạy `ruff` + test liên quan sau khi sửa file (output rút gọn); lần đầu dùng `reviewer` cho auth |
| P2 | `CLAUDE.md` theo service; xem lại số đo P0–P1 rồi chỉnh harness |
| P3+ | Thêm skill / lệnh tắt dựa trên các việc lặp lại đã ghi nhận |

---

## 12. Yêu cầu phi chức năng

### 12.1 Hợp đồng API
- URL có version: `/api/<svc>/v1/...`. Thay đổi phá vỡ tương thích thì lên `/v2`.
- Lỗi theo **RFC 9457** (`application/problem+json`): `type`, `title`, `status`, `detail`, `instance`, `request_id`.
- Truyền `X-Request-Id` và `traceparent` từ gateway → service → workflow → log.
- Có phân trang chuẩn (`limit`, `cursor`) cho các endpoint trả danh sách.

### 12.2 Dữ liệu & migration
- Mỗi service có DB role riêng, chỉ có quyền trên schema của mình. Mỗi Alembic dùng `version_table_schema=<svc>`.
- Tổng pool kết nối của các service phải nhỏ hơn `max_connections`. Ghi cấu hình pool vào ADR-004.
- Migration theo kiểu **expand → contract** (thêm trước, xoá sau), chạy thành job riêng trước khi deploy, để rollback image vẫn an toàn.
- Backup: `pg_dump` hằng ngày, giữ 14 ngày, RPO 24h, RTO 2h, diễn tập restore hằng tháng. **Đích lưu cấu hình được** (thư mục local / S3-compatible). Hiện tại **chưa có nơi lưu off-site**, nên tạm lưu trên VPS và Ansible kéo bản sao về máy của Khánh. ⚠️ Cách này không bảo vệ được khi mất cả VPS. Phải có off-site trước khi bật Live trading (cổng chặn ở P8).
- File upload: lưu trên ổ (volume), đi qua interface `Storage` để sau này đổi sang S3-compatible.

### 12.3 Bảo mật
- HTTPS; bí mật mã hoá bằng SOPS (khoá ký JWT, Bybit key, Telegram token, mật khẩu DB), có quy trình xoay vòng trong runbook.
- SSH chỉ dùng key; firewall chỉ mở 80/443 ra internet; SSH và các dashboard nội bộ chỉ vào qua Tailscale (ADR-020).

### 12.4 Landing — 3D "for fun"
- **Ý tưởng:** trang giới thiệu bản thân dạng 3D, phong cách **siêu anh hùng / bối cảnh giả tưởng**. Ví dụ: Khánh là một "kỹ sư siêu anh hùng" trong một thành phố tương lai; mỗi khu vực trong cảnh (kỹ năng, dự án, kinh nghiệm, liên hệ) là một điểm tương tác. *Sửa ở v1.13:* theo `docs/design/personal-hub-design`, cảnh là một nhân vật bay ở đầu trang, nghiêng theo con trỏ; camera không bay khi cuộn, các khu vực là khung truyện tranh trong HTML.
- **Nhân vật và bối cảnh phải tự sáng tạo.** Không dùng nhân vật, logo hay trang phục của Marvel, DC hoặc thương hiệu có bản quyền. Model 3D tự dựng hoặc lấy từ nguồn có giấy phép phù hợp (CC0 / CC-BY, ghi nguồn), ghi giấy phép trong `landing/CREDITS.md`.
- **Kỹ thuật:** `three` dùng trực tiếp, nhúng như một "island" trong trang tĩnh. Nhân vật dựng bằng code từ hình khối, không có file model hay texture.
- **Hiệu năng và khả năng truy cập (bắt buộc):**
  - Nội dung chữ (tên, giới thiệu, dự án, liên hệ) **nằm trong HTML**, để SEO và trình đọc màn hình đọc được. Cảnh 3D chỉ là lớp trang trí.
  - Cảnh 3D **tải lười** (sau khi chữ đã hiện); tổng dung lượng asset 3D ≤ ~5 MB.
  - Có **bản dự phòng 2D** (ảnh hoặc video tĩnh) khi máy yếu, thiếu WebGL, hoặc người dùng bật `prefers-reduced-motion`.
  - Mục tiêu Lighthouse (bản mobile): Performance ≥ 80, Accessibility ≥ 90, SEO ≥ 90.
- SEO cơ bản: meta, OG tags (ảnh preview của cảnh), sitemap.
- Phần 3D là "for fun" nên **không chặn tiến độ P1**: P1 chỉ cần landing có chữ cùng một cảnh 3D đơn giản. Cảnh đầy đủ làm dần như một hạng mục riêng (có thể dùng skill `frontend-design`).

---

## 13. Quy trình làm việc với Claude Code

1. Duyệt spec → commit `docs/spec.md`.
2. Mỗi phase: `/superpowers:write-plan` → `docs/plan-pX.md` → Khánh duyệt.
3. TDD → `/code-review` → `docs/learn/pX.md` + `docs/notes/pX/` → merge.
4. Quyết định mới → ghi ADR.

**Chế độ tăng tốc (mặc định):** Claude code liên tục. Khánh duyệt plan và các quyết định, còn ghi chú học tập thì đọc song song, không chặn tiến độ. Có **3 điểm dừng bắt buộc**, Khánh phải đọc và hỏi xong mới đi tiếp:
1. Sau P1: `docs/learn/p1-auth.md` (cửa bảo mật của toàn hệ thống).
2. Trước khi deploy lên internet (P6): luồng deploy, secrets, firewall.
3. Trước khi bật tiền thật (nếu có): risk gate, cách đặt lệnh, kill switch.

**ADR dự kiến:** 001 monorepo + uv · 002 Traefik (so với Kong/APISIX) · 003 tự dựng auth OIDC (so với Keycloak), verify offline thay vì forwardAuth · 004 chung Postgres, tách schema và role, pool · 005 phiên bản Python/React · 006 registry tĩnh · 007 SOPS + age.

---

## 14. Nhật ký thay đổi
- v1.14: P7 (Khánh duyệt trong `docs/plan-p7.md`, 28/12/2026): runner chạy trên host, whitelist chỉ có `restart_service` (§5.2, ADR-022, 023, 024); sửa cây thư mục (§7); P7 và P8 Khánh viết `domain/` (§3.4, §10).
- v1.13: landing theo design mới (Khánh duyệt trong `docs/plan-ui.md`, 26/12/2026): `three` dùng trực tiếp thay React Three Fiber + drei, nhân vật dựng bằng code thay glTF, bỏ camera bay khi cuộn. §6, §12.4.
- v1.12: chốt staging ở P6 (§8, §12.3, §15 dòng 2): VPS Hostinger KVM 2 (8 GB), quản trị qua Tailscale, VPS tự kéo bản phát hành (23/12/2026, ADR-007, ADR-020, ADR-021).
- v1.11: trading chuyển sang **paper trên giá công khai**; bỏ API key và đặt lệnh testnet (Khánh, 23/12/2026, ADR-019). §4, §4.1, §6, §8, §9, §10.5, §10.6.
- v1.10: chốt stack quan sát ở P5 (§6, §8): thêm Tempo cho trace, cảnh báo qua bot Telegram riêng, trần RAM cụm quan sát 1,5 GB (23/12/2026, ADR-017, ADR-018).
- v1.9: quay lại **Bybit testnet** (hoàn tác phần đổi sàn của v1.8): Khánh đã tạo được key testnet (22/12/2026). Adapter vẫn tự viết trên `httpx`, không pybit (ADR-013).
- v1.8: đổi sàn từ Bybit sang **OKX Demo Trading** (§4, §4.1, §6, §8, §9, §10, §12.3): Bybit chặn tài khoản của Khánh vì quy định khu vực (22/12/2026). OKX Demo dùng API thật, tiền ảo. Không dùng pybit; adapter tự viết trên `httpx` (ADR-013).
- v1.7: plugin dùng bản đồng bộ từ tài khoản thay vì cài ở cấp project (§11.6), vì cài trong project báo `plugin-not-installed`.
- v1.6: bỏ bài tập `exercises/`; Claude viết toàn bộ code; thêm file lưu ý theo task ở `docs/notes/pX/` (§9, §10, §13).
- v1.5: thêm §10.7 phong cách Python senior (typing hiện đại, Protocol, dataclass ở domain / Pydantic ở ranh giới, async đúng cách, structlog, danh sách anti-pattern kiểu Java, ruff rules bổ sung).
- v1.4: thêm §10.6 SOLID & Clean Code (hexagonal 4 lớp, bảng SOLID áp dụng, quy tắc clean code, công cụ kiểm tra tự động).
- v1.3: thêm §11.7 tối ưu sử dụng Claude (phân công model, 3 subagent từ P0, thói quen tiết kiệm token, đo đếm, triển khai theo phase).
- v1.2: trading phải code thật, chạy thật trên Bybit testnet (FakeExchange chỉ dùng trong test); thêm §10.5 định nghĩa "xong", cấm code qua loa.
- v1.1: mục tiêu chính chuyển sang học flow microservice + auto engine + harness Claude Code; trading test bằng FakeExchange, chạy testnet/paper là tuỳ chọn và chạy nền; thêm §11.6 harness; chế độ tăng tốc với 3 điểm dừng.
- v1.0: chốt các quyết định ở §15; landing 3D; quy định lưu từng bước ra file (`docs/progress.md`); chọn VPS trước P6 dựa trên số đo thực tế; backup tạm thời và cổng chặn off-site trước khi bật Live.
- v0.4: sửa theo review độc lập: bỏ forwardAuth; thêm bảng route, registry tĩnh; `aud` chung; gắn test theo phase; một luồng duyệt duy nhất và duyệt nguyên tử; ngân sách RAM; định nghĩa an toàn trading; backup và 2FA đưa lên P6; DB role và migration; hợp đồng API; agent chuyển thành thư viện; danh sách hoãn lại.
- v0.3: thêm thiết kế auth tự viết.
- v0.2: landing + Hub, API gateway, test, học qua code, Telegram.

---

## 15. Quyết định (đã chốt / hoãn có thời điểm)

| # | Chủ đề | Quyết định | Khi nào xem lại |
|---|---|---|---|
| 1 | learning / studio | ✅ Đúng như §4. Studio sẽ có spec riêng | Sau P8 |
| 2 | Gói VPS | ✅ Hostinger KVM 2 (8 GB), chung cho staging và prod (ADR-020). DNS ở Hostinger | P8, theo RAM đo trên VPS |
| 3 | Tiêu chí Live trading | ✅ Winrate ≥ 75%, ≥ 100 lệnh paper, PF > 1.3, DD < 10% | — |
| 4 | Nhịp độ | ✅ Khoảng 2h/ngày, không cố định; mọi bước lưu ra file (§11.5) | — |
| 5 | Lưu trữ / backup | ✅ Interface `Storage` trên ổ đĩa. ⏸ Off-site chưa có, tạm kéo bản sao về máy | **Bắt buộc trước khi bật Live** |
| 6 | Landing | ✅ 3D, phong cách siêu anh hùng giả tưởng, nhân vật tự sáng tạo (§12.4) | — |
