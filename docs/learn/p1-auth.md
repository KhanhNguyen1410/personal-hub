# P1 · Auth

## Verify token ở resource server

```
Authorization: Bearer <jwt>
   │
   ├─ đọc header chưa verify ── alg != RS256 hoặc thiếu kid ──► 401
   ├─ KeySource.get_key(kid) ── kid lạ ──► (refresh ≤ 1 lần / 30 s) ──► 401 nếu vẫn không có
   ├─ jwt.decode(algorithms=[RS256], aud, iss, leeway=10 s, require exp/iat/iss/aud/sub/jti/scope)
   └─ TokenClaims ──► require_scope ── thiếu scope ──► 403
```

Service không gọi `core` mỗi request: chỉ cần public key trong JWKS (cache 5 phút). `core` chết thì token còn hạn vẫn verify được (stale-if-error, G2).

| Lỗi bảo mật | Test chặn |
|---|---|
| `alg: none` | `test_rejects_bad_token[alg_none]` |
| Alg confusion (HS256 ký bằng public key) | `[hs256_with_public_key]` + `algorithms` cố định trong `verify_token` |
| Thiếu `kid` / `kid` lạ | `[missing_kid]`, `[unknown_kid]` |
| Ép `core` bị gọi JWKS dồn dập bằng `kid` lạ | `test_unknown_kid_refresh_is_rate_limited` (20 kid, 1 request) |
| Token hết hạn, sai chữ ký, sai `aud`/`iss`, thiếu `jti` | các case cùng tên trong `test_rejects_bad_token` |
| `core` chết sau khi đã cache | `test_keeps_stale_keys_when_jwks_endpoint_is_down` |
| Key lạ (EC, oct) trong JWKS | `test_ignores_non_rsa_keys` |
| Nhiều request cùng làm mới JWKS | `test_concurrent_refreshes_share_one_request` |
| Thiếu hoặc thiếu quyền | `test_missing_bearer_is_401...`, `test_missing_scope_is_403` |

`# JAVA≈:` `require_scope` ≈ `@PreAuthorize("hasAuthority('SCOPE_x')")`; `JWKSClient` ≈ `NimbusJwtDecoder.withJwkSetUri`, nhưng thêm stale-if-error và giới hạn tần suất refresh mà Nimbus mặc định không có.

## Đăng nhập (Task 7)

```
POST /v1/auth/login {username, password}
   │
   ├─ users.get_by_username ── không có ──► vẫn chạy argon2.verify(DUMMY_HASH, password)
   ├─ passwords.verify (thread riêng, ~50 ms) ── sai ──► audit login_failed ──► 401 (cùng body)
   ├─ needs_rehash? ──► cập nhật hash (tham số argon2 mới hơn)
   ├─ refresh token = token_urlsafe(32); DB chỉ lưu SHA-256, family mới
   ├─ access token RS256 (kid = khoá mới nhất, exp 900 s)
   └─ audit login_succeeded; Set-Cookie hub_refresh (HttpOnly; Secure; SameSite=Strict; Path=/api/core/v1/auth)
```

- **Argon2id**: hash chậm + tốn RAM, để kẻ có DB dump khó brute-force; mật khẩu do người đặt nên cần vậy.
- **SHA-256 là đủ cho refresh token**: nó là 256 bit ngẫu nhiên, không có gì để brute-force; hash chỉ để DB dump
  không dùng được.
- **Chống dò username**: user lạ và sai mật khẩu cùng status, cùng body, cùng chạy argon2 (cùng thời gian).
- **Giới hạn độ dài body** (128/1024): không để argon2 bị bắt hash chuỗi vài MB.
- `# JAVA≈:` `Login` ≈ `@Service`; `SqlUserRepository` ≈ `@Repository` (nhưng SQLAlchemy Core giống `JdbcTemplate` hơn JPA);
  `Argon2Passwords` ≈ `Argon2PasswordEncoder`.

## Refresh rotation, reuse, logout (Task 8)

```
POST /v1/auth/refresh (cookie hub_refresh, Origin phải khớp)
   │
   ├─ UPDATE refresh_tokens SET used_at=now WHERE hash=? AND used_at IS NULL AND revoked_at IS NULL AND expires_at>now RETURNING *
   │     ├─ có dòng ── token_version khớp user? ── không ──► revoke family ──► 401
   │     │                                          └─ có ──► token mới CÙNG family, hạn mới 7 ngày ──► 200
   │     └─ không có dòng ── find(hash) có used_at? ── có ──► REUSE: revoke family + audit + notify(critical) ──► 401
   │                                                └─ không ──► 401 (không có / hết hạn / đã revoke)
```

- **Một câu UPDATE** thay vì SELECT rồi UPDATE: hai request đồng thời chỉ một cái thấy `used_at IS NULL`. Cái thua quay lại trong `REUSE_GRACE` (5 giây) thì chỉ bị 401, không huỷ family, không báo critical; ngoài 5 giây mới coi là dùng lại và huỷ cả family. FE vẫn tránh bằng Web Locks (Task 11).
- **Reuse và token sai trả cùng một body** (`invalid-refresh-token`, xoá cookie), để kẻ trộm không biết đã bị phát hiện.
- **logout-all** = `token_version + 1` + revoke mọi token của user. Access token đang sống vẫn dùng được tới khi hết hạn (≤ 15 phút, spec §3.4).
- **CSRF**: `Origin` phải bằng đúng `public_origin` (so sánh nguyên văn) cho login, refresh, logout; thiếu hoặc khác → 403.

## Backoff theo IP và cảnh báo IP lạ (Task 9)

> Cập nhật P2 Task 0: không còn "kiểm tra rồi đếm sau". `LoginAttempts.reserve` vừa kiểm tra vừa ghi trước một lần thất bại (khoá dòng, transaction ngắn), argon2 chạy sau; đăng nhập đúng thì `clear`. Nhờ vậy N request song song chỉ chạy argon2 tối đa 3 lần. Xem `docs/notes/p2/task-00-backoff.md`.

- Sai 3 lần liên tiếp từ một IP thì IP đó bị chặn `1 s`, rồi gấp đôi mỗi lần (`1, 2, 4, … ≤ 15 phút`). Thất bại cũ hơn 24 h bị quên.
- **Không khoá tài khoản**: khoá tài khoản cho người lạ cách khoá chính chủ ra ngoài; chặn theo IP chỉ cản người đoán mật khẩu. Test: `test_third_failure_blocks_ip_without_locking_account`.
- **Kiểm chặn trước argon2**: IP đang bị chặn không tốn CPU của ta, và lần bị chặn không tính thêm vào bộ đếm.
- **Đếm đúng khi đồng thời**: `INSERT ... ON CONFLICT DO NOTHING` rồi `SELECT ... FOR UPDATE`, các request thất bại xếp hàng trên dòng đó.
- **IP thật**: Traefik ghi đè `X-Forwarded-For` của client (ADR-002), nên giả header không né được backoff (smoke test).
- Đăng nhập thành công từ IP không nằm trong 20 lần thành công gần nhất → `notify("login_from_new_ip", warning)`.

### Test bắt buộc P1 (spec §3.4) → test đang chặn

| # | Yêu cầu | Test |
|---|---|---|
| 1 | Token hết hạn / sai chữ ký / sai `aud` / sai `iss` bị từ chối | `libs/hub_common/tests/unit/test_verify_token.py::test_rejects_bad_token` |
| 2 | Thiếu scope thì 403 | `test_require_scope.py::test_missing_scope_is_403`, `test_auth_api.py::test_me_requires_hub_read_scope` |
| 3 | Refresh rotation | `test_refresh_api.py::test_refresh_rotates_token_and_old_one_stops_working` |
| 4 | Dùng lại refresh cũ thì huỷ cả chuỗi | `test_refresh_api.py::test_reusing_rotated_token_revokes_whole_family`, `test_refresh_concurrency.py` |
| 5 | logout-all | `test_refresh_api.py::test_logout_all_rejects_every_existing_refresh_token` |
| 6 | JWKS xoay key, khoá cũ và mới đều verify | `test_verify_token.py::test_tokens_from_old_and_new_key_both_verify_after_rotation`, `test_keyring.py::test_newest_key_signs_and_all_keys_are_published` |
| 7 | Backoff theo IP | `test_login_backoff.py`, `test_login_attempts.py`, smoke `test_spoofed_forwarded_for_does_not_escape_backoff` |
| 8 | CSRF: `Origin` lạ bị chặn | `test_refresh_api.py::test_cookie_endpoints_reject_foreign_origin` |
