# ops

## Việc của service
Tự phục hồi có duyệt (P7, ADR-022, 023, 024): phát hiện worker chết, xin duyệt trên Hub, nhờ host restart, ghi lại sự cố.
**Khánh viết `domain/`**; Claude viết test trước, review, và viết phần còn lại.
Tự verify JWT của `core` bằng `JWKSClient`; schema và role Postgres riêng (`ops`, `ops_svc`).
Có: `/manifest`, health, `GET /v1/health` (rỗng tới Task 3).

## Bản đồ file
- `domain/`: chưa có gì; Task 3 thêm `errors.py`, `playbooks.py`, `health.py`; Task 6 `recovery.py`; Task 8 `deploys.py`.
- `adapters/http/`: `health.py`, `manifest.py`, `problems.py`. `settings.py`: `HUB_OPS_*`. `bootstrap.py`: `create_app(settings, database, auth, keys)`.
- Test: `tests/unit`, `tests/integration` (Postgres thật), `tests/smoke` (qua gateway); helper `tests/support/ops_api.py`.

## Lệnh riêng
- `make test s=ops`; `make up profile="web ops"` rồi `make smoke`.
- User dev cần scope `ops:read`: chạy lại `make seed-dev-user`.

## Bất biến không được phá
- Container `ops` không có Docker socket, không có capability, filesystem chỉ đọc (có test).
- Lệnh restart chỉ chạy ở host. `ops` chỉ gửi yêu cầu, không cầm quyền nào trên máy chủ.
- "Temporal không trả lời" không phải là "worker chết".
- `HUB_OPS_WATCHED` chỉ gồm thứ thật sự chạy ở máy đó. Máy dev và CI không canh `trading-worker`.
- `ops` không import service khác và ngược lại; compose không `depends_on: core`.
- Thêm setting vào `OpsSettings` thì thêm vào `.env.example`.
- `ops` cũng là tên user quản trị trên VPS; user của runner là `hub-runner`.
