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
