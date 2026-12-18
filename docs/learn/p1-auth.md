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

- **Một câu UPDATE** thay vì SELECT rồi UPDATE: hai request đồng thời chỉ một cái thấy `used_at IS NULL`. Cái thua bị coi là dùng lại và huỷ cả family (an toàn trên hết); FE tránh bằng Web Locks (Task 11).
- **Reuse và token sai trả cùng một body** (`invalid-refresh-token`, xoá cookie), để kẻ trộm không biết đã bị phát hiện.
- **logout-all** = `token_version + 1` + revoke mọi token của user. Access token đang sống vẫn dùng được tới khi hết hạn (≤ 15 phút, spec §3.4).
- **CSRF**: `Origin` phải bằng đúng `public_origin` (so sánh nguyên văn) cho login, refresh, logout; thiếu hoặc khác → 403.
