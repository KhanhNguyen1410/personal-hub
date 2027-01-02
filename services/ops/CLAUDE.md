# ops

## Việc của service
Tự phục hồi có duyệt (P7, ADR-022, 023, 024): phát hiện worker chết, xin duyệt trên Hub, nhờ host restart, ghi lại sự cố.
**Khánh viết `domain/`**; Claude viết test trước, review, và viết phần còn lại.
Tự verify JWT của `core` bằng `JWKSClient`; schema và role Postgres riêng (`ops`, `ops_svc`).
API: `/manifest`, health, `GET /v1/health`, `GET /v1/incidents[/{id}]`. Worker (task queue `ops`): `HealthCheckWorkflow` mỗi phút, `RecoverWorkflow` cho mỗi worker chết.

## Bản đồ file
- `domain/`: `errors.py` (`OpsError`), `playbooks.py` (whitelist, `allow`), `health.py` (`is_polling`, `next_status`), `recovery.py` (`next_step`). Task 8 thêm `deploys.py`.
- `application/`: `components.py` (canh được gì), `check_health.py` (`CheckHealth`), `queries.py` (`GetHealth`), `recover.py` (các bước phục hồi), `incidents.py`, `ports.py`, `errors.py`, `paging.py`.
- `adapters/`: `temporal/{pollers,activities,workflows,schedule}.py`, `runner_socket.py`, `service_probe.py`, `db/{tables,statuses,incidents,playbook_runs}.py`, `http/{health,incidents,paging,manifest,problems}.py`.
- `settings.py`: `HUB_OPS_*`. `bootstrap.py`: `create_app`, `build_worker_dependencies`. `worker.py`: `python -m ops.worker`.
- Test: `tests/unit`, `tests/integration` (Postgres thật), `tests/workflow` (Temporal thật và time-skipping), `tests/smoke` (qua gateway); helper `tests/support/`.

## Lệnh riêng
- `make test s=ops`; `make up profile="web ops"` rồi `make smoke`.
- Worker: thêm profile `ops-worker`, rồi `make seed-service-clients`. CI không bật profile này (`make engine-smoke` cố ý dừng worker).
- User dev cần scope `ops:read`: chạy lại `make seed-dev-user`.

## Bất biến không được phá
- Container `ops` không có Docker socket, không có capability, filesystem chỉ đọc (có test).
- Lệnh restart chỉ chạy ở host. `ops` chỉ gửi yêu cầu, không cầm quyền nào trên máy chủ.
- `run_playbook` gửi đúng một lần (`NO_RETRY`); mất câu trả lời thì chỉ kiểm, không gửi lại.
- Mỗi service một `RecoverWorkflow` (`ops.recover.<service>`); nó sống tiếp sau khi bị từ chối để không hỏi lại.
- Chỉ `ops-worker` được mount `/run/hub-runner`. Client `ops-worker` không có `approval:decide`.
- "Temporal không trả lời" không phải là "worker chết".
- `HUB_OPS_WATCHED` chỉ gồm thứ thật sự chạy ở máy đó. Máy dev và CI không canh `trading-worker`.
- `ops` không import service khác và ngược lại; compose không `depends_on: core`.
- Thêm setting vào `OpsSettings` thì thêm vào `.env.example`.
- `ops` cũng là tên user quản trị trên VPS; user của runner là `hub-runner`.
