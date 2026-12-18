# Task 6: `hub_common.auth` · Những điều cần lưu ý

Code: `libs/hub_common/src/hub_common/auth/`, `libs/hub_common/src/hub_common/testing/tokens.py`
Kiểm tra: `make test s=hub_common`, `make check`

## Cần lưu ý
1. **Service phải gọi `install_auth(app, keys=..., issuer=...)`** thì `require_scope` mới chạy (nó đọc `app.state.auth`). Task 7 dùng `StaticKeySource`, các service khác dùng `JWKSClient`.
2. **Một thông điệp lỗi cố định** (`Invalid token`) cho mọi lỗi token, để không lộ token sai ở đâu. Lý do chi tiết chỉ nằm ở `__cause__`.
3. **Refresh JWKS giới hạn 30 s cho mọi trường hợp**, kể cả khi cache còn rỗng. Hệ quả: nếu `core` khởi động chậm hơn service, request đầu tiên bị 401 và request sau 30 s mới thử lại. Nếu gây phiền ở Task 10, cân nhắc cho phép thử lại ngay khi cache rỗng.
4. **PyJWT từ chối tự tạo token HS256 ký bằng PEM**, nên `TokenFactory.sign_raw` tự ghép chuỗi và ký bằng `hmac`; test alg confusion dựa vào đó.
5. **`hub_common.testing` chỉ dùng trong test** (contract import-linter). `respx` là dev dependency.
6. `iat` và `exp` đọc bằng `datetime.fromtimestamp(..., UTC)`, nên luôn có timezone.

## Lệch so với plan
- Thêm `install_auth`; `current_claims` là dependency thường. Xem `docs/progress.md`.
