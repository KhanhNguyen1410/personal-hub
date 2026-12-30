# ops

## Việc của service
Tự phục hồi có duyệt (P7, ADR-022, 023, 024): phát hiện worker chết, xin duyệt trên Hub, nhờ host restart, ghi lại sự cố.
**Khánh viết `domain/`**; Claude viết test trước, review, và viết phần còn lại.
Tự verify JWT của `core` bằng `JWKSClient`; schema và role Postgres riêng (`ops`, `ops_svc`).
Có: `/manifest`, health, `GET /v1/health`, `GET /v1/incidents[/{id}]`. Chưa có worker (Task 6), nên chưa ai ghi số liệu.

## Bản đồ file
- `domain/`: `errors.py` (`OpsError`), `playbooks.py` (whitelist, `allow`), `health.py` (`is_polling`, `next_status`), `recovery.py` (`next_step`). Task 8 thêm `deploys.py`.
- `application/`: `components.py` (canh được gì), `check_health.py` (`CheckHealth`), `queries.py` (`GetHealth`), `incidents.py`, `ports.py`, `errors.py`, `paging.py`.
- `adapters/`: `temporal/pollers.py`, `service_probe.py`, `db/{tables,statuses,incidents}.py`, `http/{health,incidents,paging,manifest,problems}.py`.
- `settings.py`: `HUB_OPS_*`. `bootstrap.py`: `create_app(settings, database, auth, keys)`.
- Test: `tests/unit`, `tests/integration` (Postgres thật), `tests/workflow` (Temporal thật), `tests/smoke` (qua gateway); helper `tests/support/`.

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
