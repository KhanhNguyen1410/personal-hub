# Xoay khoá ký JWT

Khi nào: nghi lộ khoá, hoặc định kỳ (mỗi vài tháng).

## Cách làm

1. `make rotate-keys`: tạo khoá mới trong `var/keys/core`, xoá khoá cũ hơn 2 khoá mới nhất, restart `core`.
2. Kiểm tra JWKS có cả khoá cũ và khoá mới (từ trong mạng Compose, vì gateway không công bố đường này):
   `docker compose --env-file .env -f deploy/compose/compose.yaml exec -T core python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8000/.well-known/jwks.json').read().decode())"`
   Phải thấy hai `kid`.
3. Đăng nhập thử (`make smoke`).

## Vì sao phải chờ trước lần xoay tiếp theo

- Token đã phát bằng khoá cũ sống tối đa **15 phút** (TTL access token).
- Service cache JWKS tối đa **5 phút** (TTL của `JWKSClient`).
- Nên chờ **≥ 20 phút** (15 + 5) rồi mới xoay lần nữa. Xoay sớm hơn thì khoá cũ nhất bị xoá khi vẫn còn token ký
  bằng nó, và các token đó bị từ chối (401, người dùng phải đăng nhập lại).

## Khi khoá bị lộ

Xoay **hai lần** cách nhau 1 phút để khoá cũ bị xoá ngay (chấp nhận mọi người đăng nhập lại), rồi
`logout-all` cho mọi user (Task 8).
