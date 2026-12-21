# P3 Task 0: hook nhắc `progress.md`, sửa smoke chập chờn

## Cách dùng
- Hook `Stop` (`.claude/settings.json`) chạy `python -m hub_tools.hooks.progress_reminder` mỗi khi Claude kết thúc lượt.
  Có file đổi dưới `services/`, `libs/`, `web/`, `deploy/`, `infra/`, `tools/` mà `docs/progress.md` chưa đổi
  thì hiện dòng nhắc cho người dùng (`systemMessage`). Không chặn, không tốn thêm lượt của Claude.
- Chạy tay: `echo '{"cwd":"'$PWD'"}' | uv run python -m hub_tools.hooks.progress_reminder`.

## Smoke chập chờn: nguyên nhân
- Triệu chứng: `test_learning_serves_valid_tokens_while_core_is_down` gọi `/api/core/v1/me` khi `core` đã dừng,
  `httpx.ReadTimeout` sau 5 s. Đo: 1 pass rồi 7/7 fail khi chạy liên tiếp.
- Gateway trả 502 sau **4–8 s** (`curl` đo trực tiếp). DNS trong container: `nslookup core` (busybox) trả NXDOMAIN
  ngay lập tức, nên chậm nằm ở resolver Go của Traefik, chưa rõ chính xác bước nào. Mặc định `dialTimeout` là 30 s.
- Sửa: `serversTransport.forwardingTimeouts.dialTimeout: 2s` ở `deploy/traefik/traefik.yaml`. Gateway giờ trả
  504 sau 2,0 s; test chấp nhận 502 hoặc 504. Smoke 5/5 xanh, cả bộ `make smoke` 5/5 lần.

## Chỗ dễ sai
- **Bind mount một file + `git checkout`:** đổi nhánh ghi lại `deploy/registry.yaml` thành inode mới; Docker Desktop
  (WSL) giữ mount cũ nên `core` không khởi động lại được (`error mounting ... /registry/registry.yaml: no such file`).
  Sửa: `docker compose ... up -d --force-recreate --no-deps core`. Gặp sau mỗi lần đổi nhánh khi stack đang chạy.
- Chạy smoke nhiều lần liền nhau đụng rate limit đăng nhập của gateway (30/phút, burst 10): giãn 8 s giữa các lần.
- `ruff format` kiểm cả khối code Python trong file markdown (`docs/plan-*.md`): viết plan xong chạy `make format`.

## Giới hạn
- Chưa biết vì sao resolver Go chậm 4–8 s với tên không tồn tại; timeout chỉ chặn trần thời gian chờ.
- Hook chỉ nhìn working tree: commit rồi mới cập nhật `progress.md` thì hook không nhắc nữa.
