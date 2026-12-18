# Task 10: registry, manifest, service giả · Những điều cần lưu ý

Code: `libs/hub_common/src/hub_common/manifest.py`, `services/core/src/core/{application/registry.py,adapters/registry,adapters/http/registry.py}`, `deploy/{registry*.yaml,demo/}`
Kiểm tra: `make check`, `make smoke`, `make e2e-up` + `docker compose ... stop demo`

## Cần lưu ý
1. **Đổi model manifest thì sinh lại schema:** `uv run python -m hub_common.manifest > contracts/manifest.v1.schema.json`; test `test_contract_file_matches_model` đỏ nếu quên.
2. **`registry_file` mặc định `None`** (registry rỗng) để test không cần file; compose đặt `/registry/${HUB_REGISTRY_FILE:-registry.yaml}`.
3. **Registry đọc lúc khởi động**; sửa file phải restart `core`. File sai (YAML hỏng, trùng tên, field lạ) → app không lên (`RegistryFileError`).
4. **`GET /manifest` không có `/v1` và gateway không route**; core tự gọi chính nó qua `http://core:8000/manifest` khi dựng registry.
5. **Timeout 2 s bao cả connect + đọc body** (`asyncio.timeout`), vì timeout của httpx chỉ tính từng bước.
6. **`make e2e-up` đổi `HUB_REGISTRY_FILE`** nên recreate `core` với registry e2e; chạy `make up` lại để về registry thường. Container `demo` chỉ chạy với profile `e2e`; `make down` không dừng nó nếu không có `--profile e2e` (dùng `docker compose ... --profile e2e down`).
7. `--profile web` trong `e2e-up` chưa có service nào (Task 11–12 thêm `web`); Compose bỏ qua profile không dùng.
8. Test tích hợp dùng `ManifestsByName` (fetcher giả biết mỗi `core`) nên không cần mạng; test thật qua gateway là smoke.

## Đo thật (ghi theo tiêu chí xong)
`make e2e-up` → registry có `core` và `demo` đều `available`; `docker compose stop demo` → `demo` `unavailable` sau **16.7 s** (cache 15 s + gọi lại timeout nhanh vì container đã dừng, lỗi kết nối tức thì), trong ngưỡng 30 s.
