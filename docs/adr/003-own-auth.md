# ADR-003: Tự dựng auth (OIDC rút gọn) thay vì Keycloak; PyJWT thay joserfc

- Trạng thái: chấp nhận (2026-12-18, Khánh chốt)

## Bối cảnh

Hub có một người dùng, vài service. Cần: đăng nhập, access token ngắn hạn, refresh token xoay vòng, thu hồi,
và mọi service verify token mà `core` chết vẫn chạy được (G2).

## Quyết định

- **Tự dựng trong `core`** (RS256, JWKS, refresh rotation) thay vì Keycloak. Keycloak cần ~512 MB RAM, một database
  riêng và vận hành nhiều hơn cả phần còn lại của Hub; một user thì không cần realm, client, federation. Đổi lại ta
  tự chịu trách nhiệm về bảo mật, nên có Review Focus trong plan và review Opus ở cuối phase.
- **Có `/.well-known/openid-configuration` và JWKS** theo hình dạng OIDC, để đổi sang IdP thật sau này chỉ là đổi
  `issuer` và `jwks_url` ở `hub_common.auth`.
- **Verify offline thay `forwardAuth`** (xem ADR-002): service giữ JWKS trong cache, không gọi `core` mỗi request.
- **PyJWT thay joserfc**: API nhỏ hơn, `algorithms` cố định dễ audit, đủ cho RS256; joserfc mạnh hơn nhưng ta không
  cần JWE, JWS tuỳ biến.
- **Argon2id** (argon2-cffi, tham số mặc định) cho mật khẩu; **SHA-256** cho refresh token vì nó là chuỗi ngẫu nhiên
  256 bit, không phải mật khẩu người đặt.
- **Khoá ký là file PEM** trong `var/keys/core` (git ignore, deny `Read`), `kid` = thời gian tạo UTC. Xoay khoá giữ
  2 khoá mới nhất. SOPS đến P6.
- **Chưa từng tải được khoá thì 503, không phải 401** (P2): `JWKSClient` ném `KeysUnavailable`, `install_auth` trả 503
  `auth-keys-unavailable` kèm `Retry-After: 5`. SPA đá người dùng ra trang login khi gặp 401, mà token không sai: lỗi
  nằm ở phía ta (service lên trước `core`). Khi chưa có khoá nào, khoảng cách thử lại JWKS là 1 s (thay vì 30 s);
  đã có khoá mà `kid` lạ thì vẫn là 401.

## Hệ quả

- Xoay khoá có cửa sổ chờ: xem `docs/runbooks/rotate-jwt-keys.md`.
- Dev: file khoá mode 0644 vì container chạy uid khác chủ file trên host; P6 chuyển sang secret của orchestrator.
- Mọi lỗi đăng nhập trả cùng một response (chống dò username).
