# Task 15: review bảo mật cuối P1 · Kết quả

Reviewer (Opus) đọc `.claude/tmp/review.diff` (212 file, ~10k dòng, không gồm docs/lock). **Không có mục chặn merge.**
Đối chiếu §3.4 và Review Focus 1–5: #2–#5 đạt, có test; #1 xem mục 2 dưới đây.

## Đã sửa
- **#5** `User.password_hash` có `field(repr=False)` (test `test_repr_hides_the_password_hash`).
- **#6** `create-user` trên user đã có thì tăng `token_version` (test trong `test_create_user_cli_is_idempotent`): đổi mật khẩu thì refresh token cũ chết. Hệ quả dev: `make seed-dev-user` chạy lại sẽ đá phiên cũ.

## Đã sửa sau `/code-review` PR #4 (đỏ trước, xanh sau)
- **Redirect HTTP→HTTPS sai cổng:** Traefik đổi sang cổng 443 của container; giờ `to: ":8443"` (phải khớp `HUB_GATEWAY_HTTPS_PORT`, vì file tĩnh không đọc env). Smoke test kiểm đúng cổng publish.
- **JWKS rỗng xoá cache:** 200 mà không có khoá RSA dùng được thì giữ khoá cũ (3 ca: `keys: []`, khoá không phải RSA, body không phải object).
- **IP không parse được dùng chung bucket `0.0.0.0`:** `client_ip` ném `ClientAddressUnknown` (HTTP 400 `client-address-unknown`); `SqlLoginAttempts` từ chối thay vì gộp. Test cũ khẳng định hành vi gộp đã được đổi.
- **`assert` trong code production:** `Login` dùng `_authenticate` trả `User | None`; `handle_blocked` dùng `cast`.

## Khánh đã quyết (2026-12-19), làm trên nhánh `p1-review-followups`
1. **Reload/refresh đồng thời** (mục 2 cũ): xong. `REUSE_GRACE = 5 s` trong `refresh.py`; token vừa dùng quay lại trong ≤ 5 s thì 401, không huỷ family, không critical; sau 5 s là reuse. Test hai phía biên (unit) và integration.
2. **Backoff check-then-act** (mục 1 cũ): **đã sửa ở P2 Task 0** (xem `docs/notes/p2/task-00-backoff.md`).
3. **`--forwarded-allow-ips`** (mục 4 cũ): xong. Mạng Compose có subnet cố định, gateway ghim `172.28.0.2`, `core` đọc `FORWARDED_ALLOW_IPS` (Dockerfile bỏ cờ CLI vì cờ thắng biến). Smoke test `test_core_forwarded_trust.py` chạy từ container khác.
4. **Khoá ký 0644** (mục 3 cũ): chấp nhận ở dev; việc đổi 0600 nằm ở `docs/runbooks/before-going-live.md`.
5. **Nhóm nhỏ** (hoãn, giữ nguyên bên dưới): `consume`/`add` hai transaction; bước phụ sau khi tạo session lỗi thì 500; audit `actor` có thể chứa mật khẩu gõ nhầm; role `core_svc` sửa/xoá được `audit_log`.

## Chưa sửa (gốc, trước quyết định trên)
1. ~~**[nên sửa] Backoff là check-then-act**~~ (đã sửa ở P2 Task 0) (`login.py` `_refuse_if_blocked` rồi `record_failure`): N request song song trước lần thất bại thứ 3 đều qua cổng; Traefik burst 10 nên mỗi chu kỳ thử được ~10 mật khẩu thay vì 1. *Suy ra từ code, chưa có test.* Hướng sửa: khoá dòng `login_attempts` trước argon2, hoặc giới hạn đồng thời theo IP.
2. **[nên sửa, nghi ngờ] Reload đúng lúc `/refresh` đang chạy**: server đã xoay token nhưng trình duyệt huỷ fetch trước khi nhận `Set-Cookie` → cookie cũ quay lại, bị coi là dùng lại, đá phiên và báo critical sai. Cách thường dùng: cửa sổ ân hạn vài giây (từ chối nhưng không huỷ family). Plan chủ động chấp nhận hành vi hiện tại; đổi nó là quyết định bảo mật, cần Khánh.
3. **[nên sửa] Khoá ký mode 0644** (`keyring.py`): mọi user trên host đọc được `var/keys/core/*.pem`. Dev một người nên chấp nhận; sửa bằng chạy container với uid chủ file. Đã ghi trong ADR-003.
4. **[nên sửa] `--forwarded-allow-ips "*"`**: container khác trong mạng Compose gọi thẳng `core:8000` giả được IP để né backoff. Cần giới hạn về IP gateway trước khi thêm service khác (P3+).
5. Gợi ý: stale-if-error giữ lock tới 2 s mỗi 30 s khi `core` chết (nên refresh nền); audit `actor` có thể chứa mật khẩu gõ nhầm vào ô username; role `core_svc` sở hữu schema nên sửa/xoá được `audit_log` (tách role migrator); `consume` và `add` ở hai transaction (lỗi DB giữa chừng gây báo reuse sai); origin CORS của Traefik cứng `https://localhost:8443`; `restoreSession()` reject khi mạng lỗi thay vì về `/login`; `HUB_DEV_PASSWORD` nằm trong env của `core` (bỏ ở P6).

## Chưa làm
- `/code-review` (plan Bước 3) chưa chạy; PR và CI chưa có vì chưa push.
